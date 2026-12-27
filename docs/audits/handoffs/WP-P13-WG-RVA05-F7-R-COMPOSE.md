# Parecer independente F9 — WP-P13-WG-RVA05-F7-R-COMPOSE

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato revisados | Sim | Seam privada F7, lease final critic/source e factory ownership do teacher compacto mesmo device. | CONFORME |
| 2 | Status, diagnóstico e proveniência | Sim | Gate RVA06 A3 aprovado no SHA exato, mesmos antigos paths e contadores, 6 falhas reais. | CONFORME |
| 3 | Testes analíticos prévios | Sim | Layout, cap96MiB, order/teacher/Adam e deltas congelados, testes F7/TS e F1 literal aprovados. | CONFORME |
| 4 | Confronto independente | Sim | F9 verifica A3 ZIP/receipts, same-device native observer, exact p/m/v, ciência do ator/teacher e referências. | CONFORME |
| 5 | Ownership e expected values | Sim | 7 paths F7 prospectivos, 4 reversões exatas, sem duplicar matemática científica. | CONFORME |
| 6 | CPython/Pyodide/Worker | Sim | F1/F6 tests, Node Pyodide actual stock, real Chromium software Dedicated Worker, zero PyProxy vivo. | CONFORME |
| 7 | Schema e migração | Sim | Private only, typed guards, atomic checkpoints, resource/cleanup, public routes intactas. | CONFORME |
| 8 | Evidências e resultados | Sim | Exact source/tree, artifact/hash e métricas lean/audit, falhas e limites abaixo. | CONFORME |
| 9 | Classificação experimental | Sim | Engenharia composta e ciência local R2, não produção, desempenho ou política ótima. | CONFORME |
| 10 | Limitações e falhas registradas | Sim | Actor quality ND, physical speed ND, R80/PH04 pendentes, A1/A2 negativos preservados. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — integração e QA científica.
- Commit SHA auditado: 2c2147aa7ad9b8c24b5fd3acfe2fada020356a82
- Tree auditada: 40db940c8c92161942c4d0628042e88e5013a8e5
- Data (UTC): 2026-12-27
- Veredito F9: accepted
- Escopo: implementação F7 estritamente privada de composição GPU→GPU critic u40 + R2, ciência local/engenharia no software Worker, formalização vinculada ao aceite prévio RVA06 no MESMO SHA; nenhuma alegação R80/qualidade ator, velocidade GPU física, Auto, PH04, produção, EPI/MEPI ou stable.

## Fonte e contrato

RVA05A F1 contrato privado aceito e RVA06 gate independente aprovado separadamente no mesmo commit/tree, requisito obrigatório antes de integrar este parecer. Source manifest176 SHA8c72d456de9950df02b7652278ae19140349d05b65b5f075c309d6b9041de198. Sete paths F7 avaliados exatos:
- web/worker/optimal_webgpu_rvi_selective_train.ts SHA2080f22369304f5614f2ebe10826b829964552244150eb91590e0909b21ac708, somente scoped withFinalTeacherBuffers lease.
- web/worker/optimal_webgpu_rvi_selective_train_session.ts SHAf434da7113202611ec6ca25401f8be82ea4848122b164fd93c3cc50aa17d3043, final p e consume privado.
- web/worker/optimal_webgpu_actor_r.ts SHA71cf4f0558a6593c27a99ce284fe850ed7c08e1fccd2caac7cda2f59af2d690a, private factory/transfer same-device.
- web/worker/optimal_webgpu_rva_actor_handoff.ts SHAd77d80bdbbc3f51f51c9b523151641f049c4c20245d34ccb250d7eb4799e9ab9.
- web/worker/optimal_webgpu_rva_actor_session.ts SHA7780e45ce65e06517d92300577a33598c8fc2d185b2571880a8ca7e1cfd08266.
- tests/unit/f7/webgpu_rvi_physical_session.test.ts SHA54fc29e6f128430d615a50cc59ee50658dce3434117f45add5288d67d3adebe3 (exact inverse guard, não relaxed).
- tests/unit/f7/webgpu_actor_r_session.test.ts SHA22e7d9e59a6d91ac054ef8c20c7fbe287370d9c70d561c03f125729615cf8e58.

Adendo prospectivo composição autoriza os quatro seams; F9 reconstruiu byte-exato originais (selective_train SHA2bb03989fe17b28200fbfc9ed16edb8f919c82cbdaf29ce888343562e5606a99, session SHA c800ed81199b0549b8b6cc19afc730e91271d4489f9a841cd5c07f7180332c17, actor SHA3148e95ae9514184a69e2e0c52178ddc3c9322b0e2307ae29fcb9a66160bf89d, physical test SHAbfa9f9a9fac38e21081044e1e8388dc8ee2b89ee5e4670510c6d9255e08b3455). Nenhum manifesto antigo editado; 9 total reversões incl novos testes CPU portáveis E/F/G aceitos. Produto, matemática do crítico, definição R/Adam, RNG, masks, antigo opening/trainBlock/close e PH/RVT paths preservados. F9 validou exact 176 SHA, source/tree e 12 changed blobs A3, 20/20 offline, governance format468/Ruff. F7 produtor 141/141 WebGPU unit tests, typecheck success; root preflight old Node79/79,new51/51, tsc pass.

## Literal e gate independente

```sh
python scripts/project_governance.py && python scripts/check_python_format.py && python -m pytest -q tests/unit/f1/test_optimal_webgpu_rva_compose_session.py tests/unit/f1/test_optimal_webgpu_rva_session.py && node --test tests/unit/f7/webgpu_rvi_selective_train.test.ts tests/unit/f7/webgpu_rvi_selective.test.ts tests/unit/f7/webgpu_rvi_critic.test.ts tests/unit/f7/webgpu_rvi_kernel_async.test.ts tests/unit/f7/webgpu_rvi_physical_session.test.ts && npm --prefix web run typecheck && node --test tests/unit/f7/webgpu_actor_r_session.test.ts tests/unit/f7/webgpu_actor_r.test.ts tests/unit/f7/webgpu_rvi_selective_train.test.ts && npm --prefix web run build
```

O literal está integralmente contido na cadeia A3 (acréscimos independentes de testes F1/F6 e real Node Pyodide), job161245274872 SUCCESS run52145879535 único A3, attempt1. Root preflight e execução CI todos passos exact; nenhum retry. Artifact17992060461 ZIP82666B SHA c3006b7be84c4aa14c693a548fcc87b3246546e2b6f11523526d1d59e6f621f3 baixado e checksum F9 exato; status SHA07aba89a8e2a7b597f3f15490e8043822fa000c0f945c0a808059b84b5673c06, legacy SHA804c2f18795a890173b6d42e04c04718f15dfc3b4d8d149b864e832d24d17b23, compose SHA0e2e8844651c985a35b534a397d9081aa194c70d845344fa136110b10f98c6af. Exact reverse9, source identity, legacy hash linked, software=true e hardware/qualified=false. Detalhes de ciência e comparadores no handoff independente RVA06; aceite de engenharia F7 não substitui esse gate.

Legacy old-path no mesmo source real Chromium151 software recusa physical triplet e ring u2 native20 chunks/48 minibatches/18 maps, cleanup. Q01 u40 unleased igual histórico native4126 dispatch/2221 submits/894 maps/2691 copies/80,506,412 B, 40 updates/960 Adam/66,816 origins/469,422 candidates/286 chunks. Exact mesmos source counters nos 8 composed lanes; 0 live PyProxy/native errors/remaining Python no principal. Todos 3 positivos (legacy, lean, audit) 4/4 critic trajectories enumeração, same costs [.54,.36,.36,.54] e hashes, CPU canonical/fresh/GPU comparadores accepted, zero0/4, não confundir com actor policy. A3 foi necessário por diferença legítima stock CPU SHA, canonical exact + fresh TOL64 original: 81 teacher records exact, max p64 drift5.551e−16. Sem alteração científica ou retune.

## Composição e lifecycle F7

Positivos lean e audit separados, fresh source u40 no seu próprio device, lease same-device único após final p validated (40/960, active1534/1536). Teacher compacto GPU→GPU, 55224B, source network p/m/v e model frozen, witness pre/post66560B exact, SHA69522ac1344148a6440e705ae9b44e200f129162f429bdcfc64c67475d268903, teacher SHA421791fef10579e21b22b2fd987f8070673daa5ab0e6ea9fbf989e5f41c5bc01; status [1536,1534,1534,323,969,0,2,0]. Observer F9 verifica exact buffer bindings e usage, ownership transfer teacher1 e teacherUploads0; handoff3 dispatch total, 10 D2D copies/133120B, 2 maps, 2 submits, alloc123108B, 0 writes/upload, no teacher host reupload. Device same e source immutability antes/depois. Actor initial p/m/v only4056B e uma ordem por epoch, sem readback por batch. Não há novo treinamento crítico durante R.

Cada braço R2 48 batches/48 Adam, tail62, mesmas 1534 rows x2; MSE .569986→.482284, full same-label CPU64 drift2.48984e−7, raw64 grad max1.13775e−7, zero mask disagreements. Lean/audit final network exact SHA10c4ab0938b911378a6cab88da879a5c8b1ddb52f0b6cdf06af0e1cdf78f2080 e ambos epoch packs idênticos. Lean242 dispatch/2 submits/2 maps/2 copies/10944B actor download; audit338/4/4/4/908544B, upload16840B cada, 0 teacherUpload. Actor buffers created/destroyed9/10,11/12 (ownership move), handoff4/3. Modelada reserva77,030,944/82,416,544B <96MiB; não RSS físico. Typed cap-1/zero refused resource_limit; software default refused. Stale/foreign/duplicate refusals and unchanged true. Native app destroy1, cleanup tokens/device/source true.

Seis actual fault arms: bad_pre invalid_readback antes de actor, dispatch0, epoch0/clock0 (no lease, refusals null esperado); bad_pack/post invalid_readback, dispatch242, retém epoch1/clock24; cancel cancelled dispatch121; timeout dispatch242; device_lost dispatch242. Todos restantes epoch1/clock24 exact, incomplete, cleanup, app-owned destroy1, device_loss injetor external destroy1 adicional. Source teacher own fresh and froze, no publication parcial, native actual fault true. Nenhuma sessão duplicada ou hidden fallback. F9 verificou esses campos e a atomicidade a partir do ZIP exact; raw detached packets são validados pelo gate e descartados.

## Disposição

Aceite independente F7 RVA05 limitado à composição privada u40+R2, ciência local/engenharia e segurança do lifecycle, após formal RVA06 aceite no mesmo SHA. Preserve anteriores e negativos A1/A2. Nenhum claim produtor/public route, Auto, hardware, velocidade, PH04 ou qualidade fechada do ator (ND) ou R80. Stable/EPI/MEPI intocados.
