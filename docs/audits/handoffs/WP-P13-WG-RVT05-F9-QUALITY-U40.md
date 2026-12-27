# Parecer independente F9 — WP-P13-WG-RVT05-F9-QUALITY-U40

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato revisados | Sim | Sessão residente seletiva privada, treinamento u40 contínuo 20 blocos, mesmos F1/F7 e A2 validados. | CONFORME |
| 2 | Status, diagnóstico e proveniência | Sim | 6 recibos exatos, source/tree/dispatch/manifest85, 246 pacotes de fronteira, history hashes/targets/permutação, contadores independentes. | CONFORME |
| 3 | Testes analíticos prévios | Sim | RVT01/02/03/04/04D/04E aceitos, Q01 referência histórica congelada, piloto antes de heldouts, comparação/replay sem alteração. | CONFORME |
| 4 | Confronto independente | Sim | 6 Worker reais software, todos 486 split-boundaries, 400.896 origens e 2.821.332 candidatos, actual replay e qualidade elegível. | CONFORME |
| 5 | Ownership e expected values | Sim | Mesmo candidato exato A2, nenhuma alteração matemática, seed, carga, deadline, fixture, tolerância ou baseline. | CONFORME |
| 6 | CPython/Pyodide | Sim | Chromium151/Pyodide0.27.5 real software, CPU independentes FP32/64, zero proxies/sessões/erros. | CONFORME |
| 7 | Versão e migração de schema | N/A público | Sessão privada research-only Q01 com envelope prospectivo96MiB; perfil público mobile permanece recusado. | N/A |
| 8 | Evidências e resultados | Sim | 6/6 sucesso, 240 updates reais, 5760 clocks, 36/36 políticas chegam e permanecem, mesmos custos/hash de trajetórias FP64, zero0/36. | CONFORME |
| 9 | Classificação experimental | Sim | Qualidade Q01 elegível validada no Worker software, sem física/speed/ator/Auto/produto ou garantia global. | CONFORME |
| 10 | Limitações e falhas registradas | Sim | A1 anterior negativo, A2 u2 ND preservado; ausência de desacordos naturais u40 não é prova universal, prova h±/k± original permanece separada, pesos não bitwise e residual não zero. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — integração e QA científica, não implementadora F1/F6/F7.
- Commit SHA auditado: c5d0d9e43f143ee723da43bed1c927dc53aab41c
- Tree auditada: 89a874ab373f720987ea7668bd003a3b82bd2c39
- Base de dispatch: ab3e7c27c3d2359e2f4a4267537a20cc1386957e, state a3c7cf42c1d56e12b3ccd46b020921648a480fe0 (401/443/33; RVT03 e RVT04 ACCEPTED_BY_F9 assessed_commit c5d0d9e4, RVT05 PENDING). Comparação remota independente: somente state e dois handoffs após candidate, todas fontes idênticas.
- Data (UTC): 2026-12-27
- Veredito F9: accepted
- Escopo: treinamento seletivo integrado realmente residente em Worker WebGPU **software**, Q01 u40 elegível: 3 pilotos + 3 finais congelados, política por enumeração independente como diagnóstico de qualidade. Não ator MLP, WebGPU físico ou ganho de tempo, consumo físico de RAM, Auto, UI/produto, EPI/MEPI, stable, VANT ineligible ou garantia geral.

## Identidade, literal e cronologia

Candidate exato A2 já auditado nos pareceres RVT03/RVT04. Fonte85 SHA bc51509095284b575df1f3307d8862cae713185f6e1b26b3590deec2a7af91e6 blob5c5d312ae45ee05c12f651cec332ecb83e4796cf; workflow `.github/workflows/wg-rvt-quality-u40-a2.yml` blob0892639c9a2541df5a652199c606225d099fa615 SHA73b2249ded8feacaef5cd18e46b6ffb1e34b6516d79607b5972f9d545e6a739d idêntico entre candidate e dispatch. F7 exact trainer95f40a290cea32495bebc4f0c8de44787c7b1ec5 SHA2bb03989fe17b28200fbfc9ed16edb8f919c82cbdaf29ce888343562e5606a99; preflight77 SHA4135172dbb6a4e1b1ae26b2a25d9f0a7181ac94c4587a0f33ef7bae17457e34e; session JS19c2f744a74acca339210cbd8c0844e3ac6bc53af782e3728a902ecc17ea6e42, dedicated A2 Worker18ff22eacc49599db0c12b502f5c883ab8c9831df72396c7c6ad0114d8eebbc5. Original A1/RVT04D/RVT04E manifests e negative audit intocados. Sem alterações na fonte após A2 aceite. Prereg original u40, A2 trace extra validator e continuação prospectiva unchanged.

Literal exata CI em cada uma das seis células RC0 e release verify posterior RC0:
```sh
python scripts/project_governance.py && python scripts/check_python_format.py && npm --prefix web run typecheck && node --test tests/unit/f7/webgpu_rvi_selective_train.test.ts tests/unit/f7/webgpu_rvi_selective.test.ts tests/unit/f7/webgpu_rvi_critic.test.ts tests/unit/f7/webgpu_rvi_kernel_async.test.ts && npm --prefix web run build && RVT_STAGE=u40 RVT_RECEIPT=/tmp/wg-rvt-u40-receipt.json RVT_PRIVATE=/tmp/wg-rvt-u40-private timeout 6600s python tests/performance/webgpu_rvi_selective_train/scan_split_a2/browser_gate.py && RVT_STAGE=u40 RVT_RECEIPT=/tmp/wg-rvt-u40-receipt.json RVT_PRIVATE=/tmp/wg-rvt-u40-private timeout 1200s python tests/performance/webgpu_rvi_selective_train/scan_split_a2/quality_check.py
```
Uma chamada manual run52062507251 attempt1. F9 monitorou o roster: inicialmente somente piloto0/9/17; todos três concluíram success antes da criação dos três final jobs7/23/41 pela dependência `needs: pilot` (nenhuma chamada heldout manual). Todos seis conclusion success. ZIP CRC e SHA/receipt SHA verificados independentemente; status complete success, science=true, functional=true, software=true, quality accepted eligible. Dispatch head ab3e7c27... e candidate c5d0d9e4... distintos e exatos, same original Q01 fixture/physics/split/init/typed identities, release checks. Chromium151.0.7922.34, Pyodide0.27.5, locked Node24.22.1/Python3.12.14/Rust1.100.1. 180min job, setup45min, browser6600s, CPU1200s, initial75s, per-block285s/outer300s, sem redução de trabalho/extensão de prazo.

| fase/seed | job | artifact | ZIP bytes/SHA256 | receipt SHA256 |
|---|---:|---:|---|---|
|pilot0|160978568237|17957193485|22825 / fd89333fe82ec8b6d4318ec8d62c30829b55313aa3be72ba8f974ef93d1e0cd9|6bb00388c142b3959c4ad6f40f91f73cc6b87149cd0f707a021276e2de13bbc8|
|pilot9|160978568285|17956804946|22639 / e2424a8ccf7f8b6a4465c521fdf62b24c389de52ac52676702c5c3048b3be8d4|1b810d5f5d4c13146974776f987ea334660df69e4daf9430a419a55355fd3860|
|pilot17|160978567954|17956613253|22626 / f4fd2a7141c0ce85ce5562a9b1ad93a763ebce6ea6fc33bbfe622bb800e51d4c|4752c10a189ef4125deedce407ca55ec383ecc85732a5e3e808fe9c4a9452465|
|final7|160980955998|17956444651|23169 / 7a3d660f66e6704b3ccac39ab9bd2b1fb85681528425281625c50fc519e77916|9b7c17a1b1ef938f2cd1516d11574df835b5a59d2bcf894d8ee805cf4a20ed25|
|final23|160980956025|17957791269|23226 / 9089ef355bcb810cbbae264faec291f2bcf9f93b62c1f974366b81699e9b1c01|b4318614f004b8a6bbe398e3aee87069195da0e1c6a473722d132f44e9f55b59|
|final41|160980955960|17956668947|23164 / e7e80585320105a38682557942713a1b4654aeac3e116cc9e8f2d48213acc663|1ac60f79b6027ce62c792eb596bbe386900c9bdb1a4a06245053f0b104a40241|

Independent F9 public receipt audit rederived exactly native counts, boundary/checkpoint/clock chronology, same source/tree/dispatch; validated all quality starts, costs, eligible baseline, guards, regret, replay, negative arms, reference production checkpoint hashes; all6 pass. Gate itself CPU full raw actual packets independent (private, erased, only sanitized summaries returned); public recheck does not pretend to replay unavailable raw data outside the gate.

## Treinamento real e validação científica

Per cell 40 complete updates, 960 Adam clocks, 20 continuous two-update blocks (same live session/device/parameters/m/v), 41 native boundary packets/81 split-boundaries (2 each update+fresh train-only final), 66.816 origins, 286 chunks; true counts 21 buffers/10 pipelines/7 binds/9 modules, 1.716 stock teacher dispatch+286 witness+82 validator; total4.126 dispatch, 894 maps, actual 960 minibatches. 40 exact packs, final unchanged committed digest; same-snapshot replay all parameters/m/v and exact permutation/clock targets from native. Q01 raw original DTO and public profile mobile refusal unchanged, private modeled reserve71.437.752B under96MiB (not RAM measured). Seed0 supplemental continuation after actual two commits and third teacher prefix canceled, own digest/clock48 retained, 19 chunks/5 validator/48 minibatches/2 pack, zero partial work; seed9 cap−1 and normal software refusal typed, no allocation. Cleanup zero Python sessions/proxies/liveProxyAtNative/native errors across six.

Positive totals only: 240 actual updates, 5.760 optimizer clocks, 120 continuous blocks, 246 packets/486 split-boundaries, 400.896 origins/2.821.332 candidates. Per seed 0/9/17/7/23/41 candidates 469422/470658/470781/469887/469926/470658, exactly historical independent CPU eval totals. 126 separate buffers across6 sessions (aggregate explicitly allocated9.420.888B not peak/concurrent or physical RAM), 60 pipelines; 1.716 teacher chunks/10.296 stock teacher passes+1.716 witness+492 validator, 24.756 dispatch, 13.326 submits, 5.364 maps, 16.146 copies483.038.472B, uploads1.915.512B/10.200 writes, downloads223.972.224B; 1.692 progress packets216.576B, 240 packs4.064.640B, postcommit diagnostics205.258.752B and witness14.432.256B, 246 freezes/240 retentions. All exact native chronology and bounds individually checked, no CPU numerical feedback or hidden work reduction. Supplemental diagnostics/faults not counted.

Guard totals 1.539/1.539 resolved, safe270.758, terminal128.230, no_proposal369, zero false_negative/unresolved/original sign disagreements Q01. DS error max1.2212453270876722e−14, orig_hk1.0728836059570312e−6, du_orig/used7.82310962677002e−8; no claim of natural nonvacuous sign correction here, prior actual u2 VANT0 corrected1 and isolated h±/k±4 remain evidence in their own scopes. All flags/order/used signs independently checked, no near-kink regret exclusion. Worst per-boundary exact gate metrics:

| métrica | FP32 | raw64 | represented64 |
|---|---:|---:|---:|
| stage score |4.17233e−7|3.83887e−7|3.84685e−7|
| stage regret max |1.49012e−7|1.00896e−7|1.00897e−7|
| stage regret p95 |0|0|0|
| final score |4.17233e−7|3.65030e−7|3.68518e−7|
| final endpoint |4.76837e−7|5.08260e−7|5.05601e−7|
| final gradient |4.32134e−7|4.44311e−7|4.43391e−7|
| final relative95 |1.52473e−6|1.49885e−6|1.49899e−6|
| final regret max |2.38419e−7|3.20749e−7|3.20767e−7|
| final regret p95 |5.96046e−8|1.91361e−8|1.91632e−8|
| score_vs_greedy |4.17233e−7|3.72694e−7|3.76207e−7|

All well below historical max1e−4, p95 regret1e−5, relative95 gradient1e−4; no changed threshold. Adam same-snapshot replay max p1.7881393433e−7, m1.1175870895e−8, v2.1827872843e−11; all original allclose limits atol1e−5/rtol1e−4. Six isolated minibatch native diagnostics,96 FD tested/0 excluded, max FD1.0370235781e−8, gradient error1.1175870895e−8, not positive training credit. Full final parameter drift versus independent CP32 max4.768371582e−7 and CP64 max0.0036401002 (seed0), same output policies nevertheless; final Bellman residual finite nonzero (max0.108221397, max p95 0.046681702, max mse0.000545619), does not prove exact convergence or global optimality. No retune.

Every primary historical production FP64 checkpoint matched exactly, unlike two u2 cross-runtime hashes noted previously. Exact hashes seed0 860187f7e7baa419746c8ef5c4d186a9bea30a5c4ab69266a4beaddf27459bc6, 9 b9d16f29d436c03e98fda29c2b1b5c59a52a4dd5be658c5c46dabc8458aae6eb, 17 953723a91a6c840d841d3369984c1b45e4ac8b9e4f834e5229f581f6213b667b, 7 03befea8af8a14a23b88ed3900b60ad691189f60827b7605117da7a7b251c441, 23 556be8499d54e5be08287eb79ff0a0bda6725596dce05b02d4126784d64ffe59, 41 367255ab882f1d94ef963901417ee84eecbe0d6fcca4b3a81bd03f15fda1e5b8. No relaxation of exact Q01 identity; independently matched CPU reference and actual candidate evaluation counts.

## Qualidade elegível realmente validada

All six quality accepted, all trajectories disjoint from training/validation (raw and F32); exact original independent external enumeration policy diagnostics, arrival28s/window3s/substeps3/action3, no retune. All 36 starts (12 pilot +24 heldout) for **GPU-trained critic and CPU FP64 reference** reached target, stayed, completed post-window, fully finite, state/action admissible, outside=0/exits=0; zero control 0/36 arrival or stay, domain_exit, nontrivial baseline. All 36 complete trajectory hashes CPU/GPU IDENTICAL and all arrival costs identical, so criterion median/max ≤1.05*reference+.18 trivially satisfied exactly:
| fase/seeds | starts | CPU/GPU reached, stayed, admissible | zero arrival | cost median/max both |
|---|---:|---|---:|---|
|pilot 0,9,17 (each)|4|4/4 each|0|0.45 / 0.54|
|final 7,23,41 (each)|8|8/8 each|0|0.54 / 0.90|
Every pilot full result preceded heldout jobs; no selection after seeing results, all seeds accepted. Q01 example qualifies quality on this frozen battery only. Unlike prior u2 ND, here reference **eligible** and baseline demonstrably nontrivial. Does not imply equality of weights, exact value function, arbitrary problem, Cessna/VANT quality or physical GPU timing.

## Disposição

RVT05 accepted for Q01 integrated software Worker critic training and eligible quality, same candidate as RVT03/RVT04. No native actor residence, no physical performance comparison, no Auto/production promotion or generalized per-profile qualification. Original RVT04 A1 negative and A2 u2 quality ND preserved, RVT04 A3 unused, old RVI04A/04 negatives preserved; P03/P04 teacher-only, RVT04D diagnostic-only, RVT04E init-only scopes still distinct. One u40 campaign, no duplicate. No source modification by F9. As next optional scope, recommend matched actual physical benchmark first (same exact workload/CPU-Rust reference/quality and actual hardware adapter, no software fallback masquerading as hardware) before investigating resident actor and generalized loss terms; these are separate future WPs requiring prospective authorization and no implied product promotion. 
