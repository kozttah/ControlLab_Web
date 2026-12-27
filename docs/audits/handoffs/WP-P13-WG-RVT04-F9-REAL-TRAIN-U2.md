# Parecer independente F9 — WP-P13-WG-RVT04-F9-REAL-TRAIN-U2 (campanha A2)

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato revisados | Sim | Privado F1/F7 exato, seis DTOs originais, 2 updates, frozen critic/Adam/targets por GPU, F1 ticket/permutation e atomicidade. | CONFORME |
| 2 | Status, diagnóstico e proveniência | Sim | Fonte/tree/manifest85/fixture/bundle/Worker/wheel/bridge exatos; native traces independentes, actual rows/metadata/witness na fronteira após commit, zero proxy. | CONFORME |
| 3 | Testes analíticos prévios | Sim | RVT01/02 aceitos, RVT04D/04E diagnóstico/preflight aceitos, correção split F6/F9 equivalência, 63 Node, RF9 synthetic CPU/verifier double, todos critérios prospectivos intactos. | CONFORME |
| 4 | Confronto independente | Sim | Seis Worker reais software, 28.800 origens/188.571 candidatos em todos snapshots reais; same-snapshot FP32/raw64/represented, guard masks/DS/regret/replay p/m/v/clock, P04 testemunhos e FD. | CONFORME |
| 5 | Ownership e expected values | Sim | A2 sete arquivos F9 novos, qualidade byte-equivalente exceto root depth, F7 exato preflight aceito, nenhuma alteração de matemática/tolerâncias/fixtures/dados/ordem ou orçamento. | CONFORME |
| 6 | CPython/Pyodide | Sim | Literal CI 6/6, Chromium151.0.7922.34/Pyodide0.27.5 actual dedicated software, CPU independent references, proxy/device/buffer cleanup. | CONFORME |
| 7 | Versão e migração de schema | N/A público | Métodos privados e scope receipt, nenhum RPC/UI/Auto ou default público alterado. | N/A |
| 8 | Evidências e resultados | Sim | Seis ZIP/receipt CRC/SHA e identidades verificadas; 12 commits/222 clocks, 1.368 dispatch, guard131 resolved/1 sinal original corrigido, zero false-negative/unresolved, 20 adversários. | CONFORME |
| 9 | Classificação experimental | Sim | Ciência integrada u2 positiva sob tolerâncias congeladas, qualidade externa ND em todas seis (zero trivial/ref inelegível), sem performance física, qualificação ampla, actor ou produto. | CONFORME |
| 10 | Limitações e falhas registradas | Sim | A1 0/6 abertura negativa e história RVI04A/04 intactas; hash CPU cross-runtime ring9/VANT9 distinto registrado sem alegar bitwise; Q01 u40 precisa gate próprio. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — integração e QA científica, não implementadora F1/F6/F7.
- Commit SHA auditado: c5d0d9e43f143ee723da43bed1c927dc53aab41c
- Tree auditada: 89a874ab373f720987ea7668bd003a3b82bd2c39
- Base: dd10d5f69b1263b05413ac8589b76b487164c7a8 (A2 plan/path-only amendments prospectivos, 399/443/33).
- Data (UTC): 2026-12-27
- Veredito F9: accepted
- Escopo: somente **treinamento residente seletivo integrado real u2 software Worker** e conformidade numérica/funcional da bateria congelada. Qualidade em malha fechada medida separadamente **ND** por critérios de elegibilidade originais em todos seis, não aprovação de qualidade útil. RVT03 engineering depende deste aceite; RVT05 u40 apenas após RVT03 também formalmente aceito pelo mesmo candidate e gate separado piloto/final. Não física/desempenho/Auto/produto/UI/ator/EPI/MEPI/stable.

## Proveniência e execução literal

Diff remoto independente base→candidato sete adições F9 somente, nenhum F7, F1, F6, histórico ou state alterado após planejamento. F9 verificou Git blobs, montou SHA Git tree completa de bf5826aa e42 overlay exatos =89a874ab373f720987ea7668bd003a3b82bd2c39 (2.334 entradas). State ca739e1864aab286bfafb7607c309648b9e62f5f, RVT04/03/05 PENDING antes deste parecer, RVT04D/04E accepted. Nova prereg aditiva blobd0f28f23cf7093d59e397864488d88730370d4d2, SHA22b55738ef26e4018fae235319546dc8eddf003fc411e40d9cfcd78b7dbe5812. Alterações em acceptance_cmd apenas path para harness/workflows aditivos, antigos predicados e requisitos todos preservados, novos counts/unknown-status negativo suplementar prospectivos. A1 original run52054987430 0/6 failure antes block_start, source dc25944878f141f6eadf477b25fcc770de4b9803/tree557eff86ad8374147011cd35a1b8bbbedf6ce0e3 original manifesto65 9fb666e65d3401105b622f662b6729a4bc133bb97d78d3f5317ffc37954b02c0, todos seis negativos intactos `docs/audits/FASE_13_RVT04_A1_NEGATIVO.md` blobf83c3318. RVT04D localizou pipeline_scan, RVT04E preflight nativo corrigido ring9 abriu46.874ms sem alterar original75s; ambos aceitos em escopos separados, não consumiram A2. RVT04 A2 verdadeira segunda tentativa, não reset do budget.

Manifesto A2 85 paths SHA bc51509095284b575df1f3307d8862cae713185f6e1b26b3590deec2a7af91e6 blob5c5d312ae45ee05c12f651cec332ecb83e4796cf, contém 77 preflight source paths idênticos ao aceite RVT04E + manifesto77 SHA4135172dbb6a4e1b1ae26b2a25d9f0a7181ac94c4587a0f33ef7bae17457e34e, mais 7 novos source paths/PREREG aditivo. Preflight F7 trainer 2bb03989fe17b28200fbfc9ed16edb8f919c82cbdaf29ce888343562e5606a99 blob95f40a29 e testes bf1c14312e09ca0e826ab5173e8f53d79d7c2a9c8fc04450e87960b06106ee3c blob41486208 exatos. Novas fontes observer:
- `.github/workflows/wg-rvt-train-u2-a2.yml` blob54d25dc8ae5e4bc0505dfbdf165e44596c426680 SHAba47158b66d3831370038b1742f69e1316236821521688ae7c161750e6c051e4; `wg-rvt-quality-u40-a2.yml` blob0892639c9a2541df5a652199c606225d099fa615 SHA73b2249ded8feacaef5cd18e46b6ffb1e34b6516d79607b5972f9d545e6a739d (não executada).
- `tests/performance/webgpu_rvi_selective_train/scan_split_a2/browser_gate.py` blobfe1542d3fefd4afe6930b194f145f957aa6cd895 SHA7142513d73feeeaaa7e72e4fd834e6b18781ba9c9973b647501874aae2769b15; `quality_check.py` blob0b12568ce09e13298972f90b1fe5c04d1920c695 SHAee511762099a3e34c444bd9e9fdc926d4619838c5b3dfca2b9fc39bf528eae20, byte idêntico ao original exceto ROOT parent depth; `native_check.mjs` blob10c89faad4f74326eb2bca9d9a00039858405e99 SHA261bd30b3a25f59df01246a2e895b18bf26d1730bd28be0baff6dcf00cb0286d; `worker.mjs` blob25d34c094cabf437c8e5be4fa1005657ab4e9855 SHAff34940ca0acc0cd1e5ac947000e683b1713614c83461c9c295b2e856e4d0501.

Literal CI em cada célula RC0 e `build_release.py --verify` posterior RC0:
```sh
python scripts/project_governance.py && python scripts/check_python_format.py && npm --prefix web run typecheck && node --test tests/unit/f7/webgpu_rvi_selective_train.test.ts tests/unit/f7/webgpu_rvi_selective.test.ts tests/unit/f7/webgpu_rvi_critic.test.ts tests/unit/f7/webgpu_rvi_kernel_async.test.ts && npm --prefix web run build && RVT_STAGE=u2 RVT_RECEIPT=/tmp/wg-rvt-u2-receipt.json RVT_PRIVATE=/tmp/wg-rvt-u2-private timeout 300s python tests/performance/webgpu_rvi_selective_train/scan_split_a2/browser_gate.py && RVT_STAGE=u2 RVT_RECEIPT=/tmp/wg-rvt-u2-receipt.json RVT_PRIVATE=/tmp/wg-rvt-u2-private timeout 300s python tests/performance/webgpu_rvi_selective_train/scan_split_a2/quality_check.py
```
Local F9 governança399/443/33,439 strict Ruff, TS/Node63/63 na fonte exata, quality synthetic CPU-only 4800 rows/29472 eval/ND, independent native transaction verifier lifecycle DOUBLE actual Pyodide/F1 (ring0 250 dispatch/58 maps/48 clocks), F7 peer independente exato double e revisão legal WebGPU da injeção unknown code; mock não execução nativa, CI actual abaixo é a prova. Browser/software Chromium151.0.7922.34, Pyodide0.27.5; release49 assets idêntico original A1, manifest85a8fa2a19f504bdb8e546bc1b2e6178d0f9ab55b8de245de6358618505a67c4, Worker produção c2720d8edd03499daeda84551d226c0421e6acc75c1bd8e91477577f2e7faf94, wheel67a8df995daf4d07e88d6121c161fa91fe484dfc2abfbdbb92c21c7d853a78a1. Session JS19c2f744a74acca339210cbd8c0844e3ac6bc53af782e3728a902ecc17ea6e42 exact preflight, A2 dedicated worker18ff22eacc49599db0c12b502f5c883ab8c9831df72396c7c6ad0114d8eebbc5, native checker261bd30b… and bridge all12 SHAe3f65fa2d702a0cecf1e085b071ab750865d9c41f3ef669cfb309d02952b4182. Node24.22.1/Python3.12.14/Rust1.100.1 locked workflow, no skip, no extra numerical assumptions.

## Evidências reais: seis células A2, todos positivos

Uma chamada manual `workflow_dispatch`, run52059938018 attempt1, seis jobs todos conclusion=success. Metadata exact branch main/head candidate, ZIP CRC e SHA, receipt SHA verificados independentemente. ZIP só status.json e receipt.json sanitizados, raw privados efêmeros excluídos, nenhum raw publicado. Status complete success true; receipt functional=true/software=true/science=true, quality ND. A2 = 6/6 sem retry.

| perfil/seed | job | artifact | ZIP bytes/SHA256 | receipt SHA256 |
|---|---:|---:|---|---|
|ring0|160970460339|17956496737|7024 / 0032b9aae157c70031b47f210ee9a167aff33fc5ba8fbbeb4e90cb4ac2152708|47717f466fe64d12a308ade3d8d1dfa97a6787ac5481734d5ccd0ecf4efba954|
|ring9|160970460230|17956990040|7025 / 2492c2036e99d6e57d4d1af25dc588da54645f28f34c60a7a138399987f4cc92|83968390c7d4cecfd45880c3d20766735de6709674759fbdc11869870035b995|
|ring17|160970460343|17956157618|7134 / 3ce86e578bbd7bef10110f6ed3901f280c39a74e2384c221ffc659184be5ff93|695a963e2cb5a95fcbca10a726cdc505760036414b0ab96e1f77c22930133359|
|VANT0|160970459958|17956067697|6834 / 65c31921df664c1b479a5291c6b60d8710595c39161639dfc9facb933a9da0d0|54ff30a3a60b2e8374775ad9db2dafa7bbdd3e85eb47a5fe94d08d0dd8488886|
|VANT9|160970460690|17956627239|7099 / 66d88c71e823beeee47b9cd638b42b45046170f093d0668738095b4bfa8286dc|f5854fdccf4ddfde217d3350e47e200661433628da831afb3efc1520b4f89361|
|VANT17|160970460225|17956223648|6902 / 253f05a6a8793c16fe0bae930bb4283ac289346e755607d7ac7dc0e12cc923a9|3239a0f11faad5b7404b24162a56493dd63c280839cdb633c872c7bed156283d|

Independent receipt rechecks reconstructed counts, native cumulative+boundary chronology, final unchanged checkpoint, per-boundary teacher identity, guard counts and thresholds, reference/actual raw & typed identity, exact final clock, negatives, isolated witness and optimizer; all six passed. Each positive two full committed updates and fresh train-only final, 3 raw boundary packets (2 update+1 final), 5 train/validation reports -> total18 boundary packets,30 split-boundaries,28.800 origins,188.571 candidates. Per cell clocks≤48 exactly: ring 48, VANT26; all seed clocks identical CP reference; actual candidates ring0/9/17 33600/33645/33654, VANT0/9/17 29472/29274/28926, same CPU reference counts. 12 commits,222 minibatches.

### Native positive training (sem extras/negatives)
Per cell 21 buffers,10 pipeline,7 binds,9 module/info,20 teacher chunks,120 stock passes,20 witness, **6 validator passes**, 3 frozen copies/2 retention, 2 packs. ring 250 dispatch/131 submits/183 copies/58 maps; VANT206 dispatch/105 submits/179 copies/54 maps. Aggregate 126 explicit buffers across separate sessions (modeled device allocation aggregate9.419.772B, not concurrent peak or physical memory),60 pipelines,120 teacher chunks,720 stock+120 witness+36 validator, 1.368 dispatch,708 submit,1.086 copies33.649.848B,336 maps15.996.384B,558 writes341.100B. Exactly 84 progress packets 10.752B,12 packs203.232B,120 postcommit diag14.745.600B,120 witness diag1.036.800B,18 freeze/12 retention. No extra upload/dispatch between retained teacher except new ordered validator in same encoder, no readback intermediate, only scheduled compact128B progress/16.936B pack then isolated diagnostics; counters and exact sequence independently validated by native API observer. Remaining Python sessions/proxies/native_errors/liveProxyAtNative all zero. Actual p/m/v/clock resident until exact commit, independent replay starting previous actual checkpoint/targets, same RNG permutation and history digests, no CPU numeric feedback. F1 modeled cap ring67.003.184B/VANT63.333.592B unchanged; not measurement physical.

### Ciência integrada (todos snapshots reais)
Guarda total131/131 resolvidas, safe14.726, terminal7.092, no_proposal6.851; uma divergência original h de VANT0 **real corrigida**, zero falso negativo (fora guarda), zero unresolved, used signs exatos por oráculo raw64. DS erro máximo7.7195194681e−15 (≤1e−9), orig_hk5.0663948059e−6, du origem e usado1.4156103134e−7, zero projection nonbitwise/delta. Todas flags e ordem/lanes/regret sem exclusão near-kink; max/p95 por fronteira, pior das seis:

| métrica máxima | FP32 | raw64 | represented64 |
|---|---:|---:|---:|
| stage score |1.13249e−6|1.12357e−6|1.12645e−6|
| stage regret max |1.19209e−7|1.18603e−7|1.18603e−7|
| stage regret p95 |0|0|0|
| final score |1.07288e−6|1.03721e−6|1.03667e−6|
| final endpoint |7.06315e−6|7.06937e−6|7.07214e−6|
| final grad |1.28150e−6|1.28747e−6|1.28666e−6|
| final grad rel95 |4.87114e−6|4.89255e−6|4.89656e−6|
| final regret max |1.78814e−7|1.18602e−7|1.18601e−7|
| final regret p95 |0|2.36511e−9|2.36690e−9|
| score vs greedy |1.07288e−6|1.03721e−6|1.03667e−6|

Todos abaixo limites originais max1e−4, regret p95≤1e−5, grad rel95≤1e−4 (predicado/exclusões originais). Adam replay same-snapshot p max1.1920928955e−7, m1.1175870895e−8, v1.0913936421e−11 (atol1e−5/rtol1e−4); full drift reportado separadamente, não exigência bitwise (final params vs CP32 max2.3841857910e−7, vs CP64 max2.9602442853e−7). Actual production CPU independent reference CP64 same-runtime allclose em cada CI, clocks/evals e typed/physical/split/init identities exact. 4/6 hashes final de produção local independente RVT02 e CI coincidem; duas divergências **cross-runtime explicitamente preservadas**, não critério u2 (não inferir causa de plataforma nem alterar Q01 exact gate): ring9 CI7c73579ebd928a5570215f4f3e2736e2c6805f5924ea31cc660e39fc6305edf2 local41373e7e608e550656c333bd54fc91d0bbd205ed91471de7271fde430cea3aaf; VANT9 CI94e5d322ecf06171679ae280a3b82a6d820750011b2bc83239d50eb2f015769c local e3b1b0bb972b6b081bcb7f9cba2da58431024ce1541c807112cb21cadf26ed9f. U2 gate original compara produção e oráculo same-runtime allclose, não hash cruzado; Q01 u40 exige hashes históricos conforme congelado e não relaxar se divergir. F9 script externo de conferência inicialmente assumiu incorretamente sign_disagreement original=0 e cross-runtime u2 hash equality; revisado para refletir predicados congelados (used signs exact/false_negative0, hash cross-runtime report). Não mudou gate, workload, threshold ou source pós-resultados.

### Falhas e provas suplementares (sem crédito ao treino positivo)
20 braços adversários todos conforme, inclusive cap0/cap−1/software refusal, 3 F1 limites estruturais (não hardware falso), stale/foreign/parallel, cancel/progress corruption, actual lane/command/mask/metadata tamper antes de validator, timeout map, actual device loss durante pack, nan segundo pack com próprio último update1 preservado, unresolved actual pr8 zero Adam/pack; novo ring17 unknown_status 4B copy real perm→alias entre validator/scan no mesmo encoder, pr.error16 processed1280 clock/batches0, typed invalid_readback rollback0, nenhum reg/Adam/pack, cleanup. 6 minibatch diagnostics nativos (reg+Adam) com 96 componentes FD testadas,0 excluídos, max FD1.26086e−8, erros max grad7.45058e−9, loss7.45058e−9, params2.98023e−8, m9.31323e−10, v1.36424e−12. Ring P04 witness independente 2×3: quatro h±/k± originais divergentes efetivamente corrigidos, regret 0 ou9.1791153e−6, testemunho zero exato e ambiguidade typed refused. Estes **não contam** como treino ou evidência de trajetória natural; VANT0 real correction distingue.

### Malha fechada: resultado ND, não qualidade qualificada
48/48 hashes completos de trajetórias FP64 vs GPU iguais no roster u2, mesmo custo/chegada/permanência/admissibilidade e política enumeração, todas oito por célula avaliadas disjuntas da train/val. Ring três células8/8 para GPU e FP64 **e zero**: baseline trivial, ND; VANT0 1/8, VANT9 0/8, VANT17 0/8 GPU e FP64: referência inelegível, ND. Zero VANT 2/8 chegada,0 permanência,6 admissíveis por seed. Nenhuma afirmação controle útil ou garantia geral. Q01 RVT02 CPU 36/36 aprendido e zero0/36 referência independente anterior elegível, mas gate u40 com snapshots reais ainda requerido, 3 pilotos antes dos 3 finais, nenhum heldout antecipado.

## Disposição

Aceite RVT04 A2 integrado u2 restrito acima. A1 permanece negativo e A3 não utilizada, RVI04A/RVI04 antigos A1/A2 negativos PENDING preservados, P03/P04 teacher-only originais inalterados. RVT03 pode receber parecer engineering **separado** na sequência por mesma fonte avaliada, RVT05 somente após ambos formalmente ACCEPTED_BY_F9 com assessed_commit idêntico c5d0d9e…; `wg-rvt-quality-u40-a2.yml` verifica isso no dispatch-main state e piloto matrix inteira antes de holdouts. Sem retune, sem reduzir trabalho ou aumentar deadline após resultado. O gate u40 usa exatamente Q01 0/9/17 piloto4 starts/célula, 7/23/41 final8, 40 actual updates/960 clocks,286 chunks,20 blocos contínuos75s init/285s block/300s outer/6600s total browser/1200s CPU/180min job,96MiB privado; qualificação não extrapolada ao VANT inelegível. Não autorizar physical/Auto/actor/product/EPI/MEPI/stable nem benchmark.
