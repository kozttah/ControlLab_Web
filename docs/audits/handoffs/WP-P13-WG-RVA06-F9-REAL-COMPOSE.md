# Parecer independente F9 — WP-P13-WG-RVA06-F9-REAL-COMPOSE

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato revisados | Sim | Composição privada u40 final teacher GPU→GPU R2, owner/token/generation, atomicidade e source freeze. | CONFORME |
| 2 | Status, diagnóstico e proveniência | Sim | A1/A2 negativos, E/F/G aceitos, único A3 source/tree/manifest exact, oito lanes reais e legacy separado. | CONFORME |
| 3 | Testes analíticos prévios | Sim | Pré-registro congelado, 176 pins, 9 reversões, 20 offline, tolerância original, seis falhas reais pré-fixadas. | CONFORME |
| 4 | Confronto independente | Sim | F9 baixou ZIP exato, validou SHA/receipt/identidades, contadores, ciência raw64/represented/ordered32, hashes e trajetórias. | CONFORME |
| 5 | Ownership e expected values | Sim | Delta inverso exact, fontes/manifests antigos intactos nas revisões históricas, sem matemática nova, comparadores independentes. | CONFORME |
| 6 | CPython/Pyodide/Worker | Sim | Literal exato 11 estágios aprovado, Node Pyodide stock, Chromium151 Dedicated Worker software real. | CONFORME |
| 7 | Schema e migração | Sim | Typed private scope, reservas abaixo96MiB, source/actor/lease cleanup e guardas, nenhum produto público. | CONFORME |
| 8 | Evidências e resultados | Sim | Artifact/receipts byte-exatos, sem exposição de arrays, métricas e falhas detalhadas abaixo. | CONFORME |
| 9 | Classificação experimental | Sim | Engenharia/ciência local u40+R2 software; qualidade ator ND e velocidade física ND. | CONFORME |
| 10 | Limitações e falhas registradas | Sim | Nenhum claim hardware/Auto/produção/R80/PH04; A3 última oportunidade histórica. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — integração e QA científica.
- Commit SHA auditado: 2c2147aa7ad9b8c24b5fd3acfe2fada020356a82
- Tree auditada: 40db940c8c92161942c4d0628042e88e5013a8e5
- Data (UTC): 2026-12-27
- Veredito F9: accepted
- Escopo: gate independente de composição privada residente u40+R2, Q01 seed0, Chromium151 software real, ciência local e engenharia/atomicidade; não qualifica qualidade de controle pelo ator, throughput físico, produção, Auto, R80, PH04, EPI/MEPI ou stable.

## Identidade e histórico preservado

Pré-registro83a10a8e93026cd6edcfd7dbe709c0390491d537/tree95b162dc10985eb2dc28cd0c28ae0605b557c2ca, adendos prospectivos A2/A3. A1 run52122731677 format fail, ZIP17981826450; A2 run52123757024 literal-f1 fail, ZIP17981523500; ambos sem native. RVA06D run52126406630 diagnóstico-only ValidationError; não consumiu A3. Portabilidade test-only E/F/G aceitos; CI B-sdp run52138405604 job161221352316 sucesso1525/1525. A/D/G outras frentes não verdes; não declarar CI global verde. Main antes A3 459/414/33, todos históricos preservados. Source manifesto176 SHA8c72d456de9950df02b7652278ae19140349d05b65b5f075c309d6b9041de198; F9 confirmou remote12/12 changed blobs, state dda65d21635671e876f62765c2365e138f9c2ffb, checksum176 local e delta reverso9 (4 seams F7 +5 testes F1/F6) exato no Git. Nova fonte histórica não substitui canonical expected, manifests antigos imutáveis. Root preflight governance/format468/Ruff, 20/20 offline; F9 mesmas fontes 20/20, 11 chunks literal match, todos sete deps aceitos.

Único A3 workflow_dispatch [run52145879535](https://github.com/kozttah/ControlLab_Web/actions/runs/52145879535), job161245274872 SUCCESS attempt1, source/tree/manifest acima, 11 etapas fail-stop originais + adicionais test-only pré-registradas, sem retune ou watchdog change. Literal exato:

```sh
python scripts/project_governance.py && python scripts/check_python_format.py && python -m pytest -q tests/unit/f1/test_optimal_webgpu_rva_compose_session.py tests/unit/f1/test_optimal_webgpu_rva_session.py tests/unit/f1/test_rva_historical_portability.py && python -m pytest -q tests/unit/f6/test_webgpu_rva_reference.py && node --test tests/unit/f7/webgpu_rvi_selective_train.test.ts tests/unit/f7/webgpu_rvi_selective.test.ts tests/unit/f7/webgpu_rvi_critic.test.ts tests/unit/f7/webgpu_rvi_kernel_async.test.ts tests/unit/f7/webgpu_rvi_physical_session.test.ts && npm --prefix web run typecheck && node --test tests/unit/f7/webgpu_actor_r_session.test.ts tests/unit/f7/webgpu_actor_r.test.ts tests/unit/f7/webgpu_rvi_selective_train.test.ts && npm --prefix web run build && node tests/unit/f1/rva_pyodide_contract.mjs && RVA_LEGACY_RECEIPT=/tmp/wg-rva-legacy-receipt.json timeout 6600s python tests/performance/webgpu_rva_actor_compose/legacy_regression.py && RVA_COMPOSE_RECEIPT=/tmp/wg-rva-compose-receipt.json timeout 6600s python tests/performance/webgpu_rva_actor_compose/browser_gate.py
```

Artifact17992060461 ZIP82666B SHA256 c3006b7be84c4aa14c693a548fcc87b3246546e2b6f11523526d1d59e6f621f3, baixado materializado e checksum independente F9 idêntico à metadata; exatamente três JSON sanitizados:
- status.json114B SHA07aba89a8e2a7b597f3f15490e8043822fa000c0f945c0a808059b84b5673c06 stage complete success true hardware false.
- legacy-receipt.json105946B SHA804c2f18795a890173b6d42e04c04718f15dfc3b4d8d149b864e832d24d17b23.
- compose-receipt.json253925B SHA0e2e8844651c985a35b534a397d9081aa194c70d845344fa136110b10f98c6af.
Ambos receipts source/tree/manifest acima, reverse9 idêntico a source_gate.verify offline, compose.legacy_sha256 exato; stage complete_legacy/complete_compose success true, hardware/qualified false; actor_quality=physical_speed=ND. Nenhum raw corpus, array de rede ou timings benchmark publicados. F9 verificou agregados e todas as identidades diretamente; validação de dados nativos privados ocorre no gate em CI, não alegar reconstrução desses arrays descartados.

## Legacy old-path e ciência do crítico

Recusa real physical software, sem abrir triplet. Ring seed0 u2 smoke native20 chunks/48 minibatches/0 diagnostic reads/18 maps, 250 dispatch/91 submit/103 copies/2,978,164B copies, cleanup true. Q01 seed0 u40 unleased audited exato: 40 updates, clock960, 41 retained boundaries/81 teacher folhas FP64 independentes, 66,816 origens, 469,422 candidatos, 286 chunks e 960 minibatches. Native4126 dispatch/2221 submit/894 maps/2691 copies/80,506,412B copy, allocated1,570,148B, upload319,172B, download37,328,704B exatamente históricos. Chromium151.0.7922.34, PyProxy live0, errors0, remaining_python0 no caminho principal, CPU independente somente auditoria. Lean e audit fontes frescas próprias mantêm exatamente esses números, e os seis negativos também executam a fonte u40 inteira antes da falha. Nenhum replay ou troca de teacher entre braços. F9 comparou receipt source native igualdade com legacy nos oito braços. 9 u40 completos ao todo, mais ring u2; as oito execuções compostas são braços separados, não um treino com 320 updates.

Legacy e ambos positivos quality_q01 canônica/fresh CPU: todos 3 comparadores em cada braço accepted, 4/4 trajetórias chegam, permanecem, janela completa, admissíveis/finite, exits/outside0; custos [.54,.36,.36,.54] e hashes das quatro trajetórias iguais entre todas as referências CPU/GPU, zero0/4. Fresh stock atual hash dffb424cc7faf747bc775220a06009da6ec81bb0fd7697f57404bd1e17f404b6 versus canônico 860187f7e7baa419746c8ef5c4d186a9bea30a5c4ab69266a4beaddf27459bc6, 81 records exact, atual p64 max abs5.551e−16, fraction tol5.8288e−7, original TOL64 atol1e−10/rtol1e−8, same-snapshot audit true. Não exigir igualdade bitwise entre runtimes. Gate referência histórica permanece canônica primária; CPU fresh separado, nenhuma realimentação no GPU. Legacy aggregate: raw64 final score3.422e−7, endpoint4.949e−7, grad4.443e−7; masks resolved277, unresolved/false_negative/sign_disagreement0, DS max7.605e−15. Native diagnostic legacy regression/Adam 5296B; composto não repete esse mini separado, conforme prereg.

## Composição GPU→GPU R2

Cada positivo usa teacher fresco final do próprio crítico no mesmo device; compactação stable de1536→1534 válidos, 2 inválidos, status [1536,1534,1534,323,969,0,2,0]. Teacher compact55224B, witness LE66560B pre/post idêntico, teacher SHA421791fef10579e21b22b2fd987f8070673daa5ab0e6ea9fbf989e5f41c5bc01, witness SHA69522ac1344148a6440e705ae9b44e200f129162f429bdcfc64c67475d268903; model SHAa14a7915ce5480141e357237621d7a83783f7bf93e633f67888972d899efa9f5, critic network p/m/v SHA58dd6705b62d7234cabc4f355563a359c5fccd9ea61cd6cc558cf1745878cbc3, exact same teacher proof em ambos. Handoff two pre dispatches compact/validator + one post validator, 10 copies/133120B, 2 maps, 2 submits, 4 created/3 destroyed (teacher ownership transfer), allocated123108B, 0 writes/upload. F9 observer exato do binding/usage/storage-copy-src, source freeze, same device e no teacher H2D; receipt transfer1/upload0. Source teacher raw64 vs actual GPU final independent score2.158e−7, endpoint4.549e−7, grad4.288e−7, regret max3.553e−8, 746 alternative near-tie winner differences permitidas pela métrica, zero unresolved/false-negative/disagreement. Não substituir labels GPU por CPU stock.

Ator somente R=1, 2 epochs, 48 batches/Adam clocks, 1534 cada epoch/3068 row evaluations, 24 batches de64 (tail62) por epoch, no zero skips, original order exact. MSE .5699863434→.4822835326, norm .5471136→.4540073; full same-label CPU64 drift máximo2.48984e−7. Audit 48 actual minibatches same-snapshot raw64 gradient máximo1.13775e−7, p5.85732e−8, m1.92145e−8, v1.24775e−10, raw64 y1.54896e−7; ordered32 gradient5.96046e−8, represented64 gradient1.13074e−7, zero sign disagreements todos references/rows/batches; perto de kink20/epoch, não ignorado. Final lean e audit bitwise pack SHA epoch1 c73f2afe81d080690bf998b96d4fd8aa23e1153a2f131cfc5bd2a191ccd41051, epoch2 31d644042facf2c832a1de26b12f281e3b6fc910dcea39f121b9b7dfea954c72; network final SHA10c4ab0938b911378a6cab88da879a5c8b1ddb52f0b6cdf06af0e1cdf78f2080, mesmo p/m/v. Diferenças de identity token e audit hash esperadas; não trocar checkpoints.

| Métrica real observada | Lean | Audit |
|---|---:|---:|
| Actor dispatch | 242 | 338 |
| Actor submits/maps/copies | 2/2/2 | 4/4/4 |
| Actor downloads B | 10944 | 908544 |
| Actor upload B | 16840 | 16840 |
| Teacher upload / transfer | 0 / 1 | 0 / 1 |
| Actor buffers criados/destruídos (incl ownership) | 9/10 | 11/12 |
| Actor + handoff allocated bytes nativos | 233148 | 1130748 |
| Reserva total modelada B | 77030944 | 82416544 |

Reserva modelada abaixo96MiB (100663296B), não RSS, heap físico ou benchmark. Actor p/m/v init upload4056B, duas ordens 6136B, progress64B + bias192B por epoch. Lean uma map pack por época, audit uma extra para witness completo, sem readback por minibatch. Handoff pre e post somente witness bounded. Native app device destroyed1 cada; actor/critic/source ownership e registries limpos. No PyProxy alive during native, sem fallback. Admission zero/cap-1 lean/audit resource_limit, software default refused; stale/foreign/duplicate refusals true e estado inalterado.

## Falhas reais prospectivas

| Lane | Razão tipada | Actor dispatch | Epoch/clock retido | Cleanup |
|---|---|---:|---|---|
| bad_pre | invalid_readback | 0 | 0/0 | true |
| bad_pack | invalid_readback | 242 | 1/24 | true |
| bad_post | invalid_readback | 242 | 1/24 | true |
| cancel | cancelled | 121 | 1/24 | true |
| timeout | timeout | 242 | 1/24 | true |
| device_loss | device_lost | 242 | 1/24 | true |

Todos actual_fault true, incomplete true, app destroy1; device_loss external destroy1 adicional explícito apenas injetor, outros0. Bad_pre witness alterado, recusa antes do lease/actor; refusals null esperado porque não aberto. Demais witness pre exact, refusals duplicate/foreign/stale/unchanged true. Gate verificou mutação real do status pre/post e NaN do pack, guarda de atomicidade; nenhuma época2 parcial promovida. Independent receipt assertions verificaram source hashes/trace/science/status, mesmas quatro trajetórias, cada lane e falha; sem extrapolar qualidade do ator.

## Disposição

Aceite independente RVA06, gate único A3 suficiente, preservar A1/A2 negativos e A3 prova exata. RVA05 somente após aceite separado da engenharia no mesmo SHA. Nenhum A4, nenhum novo run. R2 é diagnóstico modular e treinamento R local; R80 e qualidade da política do ator ND, velocidade física ND, sem Auto/produção/PH04/hardware. Próximos pacotes somente após decisão prospectiva, stable/EPI/MEPI inalterados.
