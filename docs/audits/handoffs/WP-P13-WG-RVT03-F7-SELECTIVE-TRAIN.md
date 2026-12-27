# Parecer independente F9 — WP-P13-WG-RVT03-F7-SELECTIVE-TRAIN (engenharia da integração)

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato revisados | Sim | Sessão privada seletiva treinamento residente, F1 exact LE ABI/ticket/permutation/clock, u2 e continuidade u40 estrutural; no public RPC. | CONFORME |
| 2 | Status, diagnóstico e proveniência | Sim | Actual packed bytes, teacher/meta/lane witness captured native postcommit, exact sanitized checkpoint/digests/histories, independent counters, no raw output. | CONFORME |
| 3 | Testes analíticos prévios | Sim | F7 local/independent63/63, actual Pyodide lifecycle double somente estrutural, F6/F9 split equivalência, 64 tamanhos mini, F9 A2 preflight e gate independent. | CONFORME |
| 4 | Confronto independente | Sim | Gate RVT04 A2 científico independente 6/6 no mesmo candidate, atual optimizer/teacher/counters/rollback; handoff separado RVT04. | CONFORME |
| 5 | Ownership e expected values | Sim | Três caminhos F7 aditivos iniciais, correção causal prospectiva e estreita dois paths sob RVT03 PENDING, históricos/stock/F1/F6/produto inalterados; F9 peer revisou. | CONFORME |
| 6 | CPython/Pyodide | Sim | Dedicated WebGPU Worker real software, Pyodide0.27.5/Chromium151, actual F1/Python + native guard and Adam, cleanup0; sem GPU física. | CONFORME |
| 7 | Versão e migração de schema | N/A público | Sessão/descriptor privado /1, sem schema/default/Auto/modo público alterados. | N/A |
| 8 | Evidências e resultados | Sim | Literal engineering exato e fonte/tree/manifest, native run6/6, 12 commits/222 clocks, exact trace/upload/readback/alias lifetime e adversários, no leakage. | CONFORME |
| 9 | Classificação experimental | Sim | Aceite engenharia u2 integrado após RVT04, continuidade u40 somente estrutural e não validada nativamente, qualidade ND. Não benchmark, física, público ou ator. | CONFORME |
| 10 | Limitações e falhas registradas | Sim | A1 0/6 negativa preservada, RVT04D localização/RVT04E preflight aceitos; status scratch confiável encoder ordenado, no arbitrary-tamper claim, u40 gate separado. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — integração e QA científica, não implementadora F7.
- Commit SHA auditado: c5d0d9e43f143ee723da43bed1c927dc53aab41c
- Tree auditada: 89a874ab373f720987ea7668bd003a3b82bd2c39
- Base: dd10d5f69b1263b05413ac8589b76b487164c7a8 (A2 plan, 399/443/33 antes dos dois pareceres).
- Data (UTC): 2026-12-27
- Veredito F9: accepted
- Escopo: RVT03 engenharia de treino residente seletivo privado em seis células originais u2 no Worker real software, condicionado a integrar antes dele o aceite científico RVT04 deste mesmo commit (dependência formal). Implementação de continuidade u40 e todos buffers/caps estruturalmente testada mas **não ainda treino nativo u40**. Nenhuma promoção de qualidade/tempo/hardware/Auto/produto UI/ator/EPI/MEPI/stable.

## Fonte e revisão

Fonte exact manifest85 SHA bc51509095284b575df1f3307d8862cae713185f6e1b26b3590deec2a7af91e6, Git blob5c5d312ae45ee05c12f651cec332ecb83e4796cf, original aceito preflight77 SHA4135172dbb6a4e1b1ae26b2a25d9f0a7181ac94c4587a0f33ef7bae17457e34e. F9 verificou remote diff e todos blobs e árvore completa reconstruída independentemente. Source F7 primeiramente publicada PENDING dc25944878f141f6eadf477b25fcc770de4b9803/tree557eff86ad8374147011cd35a1b8bbbedf6ce0e3:
- `web/worker/optimal_webgpu_rvi_selective_train_session.ts` blob5746bbd2ee69c0af3b5b663b8d420109c61c3e97 SHA c800ed81199b0549b8b6cc19afc730e91271d4489f9a841cd5c07f7180332c17, **inalterado** até candidate final.
- `web/worker/optimal_webgpu_rvi_selective_train.ts` original blob5f88a8587e1fbde230c0ec1a0238ef9ed0dd089b SHA064c985be1543f6920d255e2bbbd7c500ad6a5d0bce7de36df5f1652c0f6fc07; corrigido causalmente sob plano RVT04E para blob95f40a290cea32495bebc4f0c8de44787c7b1ec5 SHA2bb03989fe17b28200fbfc9ed16edb8f919c82cbdaf29ce888343562e5606a99 (35.194B), exact em preflight85754b4c e A2 c5d0d9e4.
- `tests/unit/f7/webgpu_rvi_selective_train.test.ts` original bloba05cb3c03e31480062a85e3f9df274ed939163e7 SHA9415dc246d5228bce95e308b470e1f48cf38eb03f4e6f158a8d9e30f4ccf855c; atualização estrutural corrige native trace expectations e testes alias/prova helper, final blob41486208c5024ee21a11384a7d8dc7ba5b68638a SHAbf1c14312e09ca0e826ab5173e8f53d79d7c2a9c8fc04450e87960b06106ee3c (26.385B).

Somente os dois allowed path replacements sob RVT03 PENDING depois de A1, sem mudança nas referências CPU, P03, operações stock RVI04 (regression/Adam/pack unchanged byte-for-byte), DTO/threshold/seed/cap/workload/deadline. F9 e F6 independentemente compararam shader helper por K70/79/90 byte-exato, scan body mesma redução serial salvo status read+unknown code reject, witness original, todos21 buffer sizes; F6 55.862 sequências abstratas (incl sticky prior error) equivalentes, eager OR incorreto (16 antes8 =>24 vs16) não usado; 64 tamanhos contíguos reg writes todos count*P. Alias `validation_codes` primeira1632 palavras de gradient buffer existente20672 palavras, write prefix a cada teacher scan, no parallel aggregation, deterministic status precedence, per-row masks intactos, reg e Adam em passes separados ordenados, reg writes tudo antes de Adam, reg flags impedem read se falha. Status intermediário de encoder confiável, não afirma universal arbitrário tamper em código0 ou dados após validator. Grupos serial validator ceil(prefix/64) antes scan1, same encoder+copy128B+map, nenhuma GPU→host extra; 21 buffers/10 pipelines/9 modules/7 binds. `progress(false)` sem validator, all counts/memory shape preserved, 6 added dispatch u2 (+82 u40 expected), nenhum corte de trabalho. A2 actual negative unknown7 COPY4B entre passes, typed16 & rollback; original faults antes de validator, guard no false-negative, no leakage.

Original A1 full u2 run52054987430 0/6 timed out pre-open block, negative audit `docs/audits/FASE_13_RVT04_A1_NEGATIVO.md`. RVT04D actual init probe accepted (scan pending43.143→75.000ms, no training); RVT04E actual corrective init accepted same75s ring9,46.874ms, validator144ms/scan1315ms, no training. Fonte F7 exact revised session bundle19c2f744a74acca339210cbd8c0844e3ac6bc53af782e3728a902ecc17ea6e42; same A2 bundle. Prior P03/P04 teacher-only accepted, prior RVI04A/04 negative PENDING intact; no old third attempt. No claims universal performance or numerical cause inside backend; measured only localization/preflight, actual integrated gate now independent A2.

## Literal de engenharia e gate dependente

Literal exata RVT03:
```sh
python scripts/project_governance.py && python scripts/check_python_format.py && npm --prefix web run typecheck && node --test tests/unit/f7/webgpu_rvi_selective_train.test.ts tests/unit/f7/webgpu_rvi_selective.test.ts tests/unit/f7/webgpu_rvi_critic.test.ts tests/unit/f7/webgpu_rvi_kernel_async.test.ts && npm --prefix web run build
```
Prefixo exatamente executado e positivo em cada uma das seis células CI RVT04 A2 c5d0d9e4, seguido de gate nativo/CPU e release verification. F9 independentemente local gov399/443/33, strict439, TS rc0 Node63/63, F7 structural producer/peer test same source and actual locked Pyodide lifecycle double with 2 real F1 synthetic structural commits,48 clocks/250 dispatch-shaped/58 maps/zero proxies. New observer native_check expected trace validated on actual F1 lifecycle double both F9/F7 separate, only structural, not credit actual train. Actual site source/worker/wheel/manifest exact; product worker unchanged; raw CPU references independently compared in actual gate. F9 no remote edits.

Dependência científica separada RVT04 accepted by F9 for exact commit/tree: run52059938018 attempt1 **6/6**, receipts/source/table detalhados em `docs/audits/handoffs/WP-P13-WG-RVT04-F9-REAL-TRAIN-U2.md` (F9 exact assessed_commit c5d0d9e4). All six actual dedicated WebGPU software, 12 complete commits,222 mini clocks, 28.800 origins/188.571 candidates,120 teacher chunks+720 stock+120 witness+36 validator,1.368 dispatch/708 submits/336 maps,1.086 copies33.649.848B,341.100B uploads/15.996.384B downloads,84×128 compact readbacks and12 checkpoint pack,postcommit-only teacher/witness diag, 18 freeze/12 retentions. Ring reserve modeled67.003.184B and VANT63.333.592B, 21 buffer allocations/cell + all destroyed, no PyProxy/Python sessions/native error remaining; not measured peak heap/physical memory. Actual guard resolved131, real one original h sign divergence corrected, zero false-negative/unresolved; all same-snapshot comparator criteria and Adam replay passed; 20 distributed typed negative arms including actual rollback/cancel/loss/timeout/invalid status and F1 structural bounds no stale adoption, six isolated reg/Adam FD diagnostics and six separate P04 witness cases pass. These proof details belong to RVT04 scientific report and are not duplicating separate credit. No physical speed or global convergence.

Closed-loop quality all six ND under original reference eligibility (all48 trajectory hashes FP64/GPU identical but reference zero trivial in ring and VANT reference inelegível). No inferred quality gate acceptance. Two u2 production reference hashes CI vs local CPU exact input identities but differing final bitwise checkpoint ring9/VANT9, same runtime independent FP64 allclose fulfilled per historical u2 criterion; detailed RVT04, not relaxed after result. No extrapolation to Q01 u40 or VANT high-order.

## Disposição

Aceite RVT03 engineering restrito somente após formalizar RVT04 accepted mesmo candidate, pois depende dele. Q01 RVT05 gate long native treino/quality tem continuidade estrutural pronta, mas não validada nativamente; source same exact, dispatcher exige accepted RVT03/RVT04 assessed_commit idêntico, pilot3 antes dos final3, critérios prospectivos long u40/clock/reserve e original reference hashes preservados. Não autorizar nenhum novo ator, GPI, físico, benchmark, Auto, UI/produto, EPI/MEPI, stable nem outra fase por esta prova. A2 positive e A3 não consumida, A1 negativo integral preservado.
