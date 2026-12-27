# Parecer independente F9 — WP-P13-WG-RVA07A-F6-R80-ORACLE

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato revisados | Sim | Novo helper privado R80, ordem streaming, identidade e stock/actual-label separados. | CONFORME |
| 2 | Status, diagnóstico e proveniência | Sim | Exatos seis perfis históricos, source e hashes; sem inventar Pyodide desconhecido. | CONFORME |
| 3 | Testes analíticos prévios | Sim | 18 novos estruturais incluindo 480 ordens e guardas, 16 R2 históricos. | CONFORME |
| 4 | Confronto independente | Sim | F9 reexecutou 34/34, comparou seis metadata/progress com arquivos RVT05 aceitos, revisou semântica e adversário. | CONFORME |
| 5 | Ownership e expected values | Sim | Exatos dois arquivos aditivos F6, sem tocar antigos oráculos/manifests; expected históricos e stock, não outputs candidatos. | CONFORME |
| 6 | CPython/Pyodide/Worker | Sim no escopo de metadados | CPython e Node real Pyodide2.0.2 metadata clock0, 480 orders; sem treino nativo. | CONFORME |
| 7 | Schema e migração | Sim | Nova API privada e guarda1920; R2 histórico cap48 imutável. | CONFORME |
| 8 | Evidências e resultados | Sim | Exact commit/tree, source2 blobs, literal, logs/metadata e testes abaixo. | CONFORME |
| 9 | Classificação experimental | Sim | Oráculo e estrutura apenas, não qualidade ou ciência R80 executada. | CONFORME |
| 10 | Limitações e falhas registradas | Sim | Nenhum piloto/heldout output, full actor/quality/physical/Auto pendentes. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — integração e QA científica.
- Commit SHA auditado: 02392a34cf7727d95d59db9bcab9e46df63ed7a1
- Tree auditada: 7a78bc1f6bfef98ca5453f8dd424b4a7b66fb8b7
- Data (UTC): 2026-12-27
- Veredito F9: accepted
- Escopo: somente novo oráculo/contrato científico e provas estruturais de R80, sem execução completa R80 ou qualidade real, sem actor GPU, hardware, velocidade, Auto, PH04, EPI/MEPI, produção ou stable.

## Fonte exata e pré-registro

Plano prospectivo aceito main70354c9ced0eb2d2dda1f3a086ce3c77866cf3dd/tree959360fde644489667b307ef7f23e7a45e0313a6, ADR blob1220db9a6ac75ee1123a931f01d77fa272a03ff1, state blob8cb72964b58ecd95eabe798e22644db450c619d9 (462/416/33). F9 confirmou diff remoto do candidato exatamente dois arquivos permitidos, blobs e SHA local iguais:
- control_lab/optimization/optimal_control/webgpu_rva_r80_reference.py 20644B SHA9d213950c1edb3305e922bcef0c6d8b737e2bf376f6b6553b65115ff89a6151e blob4d293a4188455a381797bcb83209411bda1939ed.
- tests/unit/f6/test_webgpu_rva_r80_reference.py 7490B SHA9480e91fc204cc68c972450441d0be8657226b75c367bb307e5f59626ee31d16 blob0880ef131ad021f3356a114e800e6215ea634152.
State e antigos aceites intocados; stable não alterado. R2 oracle, actor_loss_train, RVT e todos manifests/fixtures anteriores imutáveis. Sem ampliar escopo além de R-only.

## Contrato e validação independente

Roster original Q01 exato typed/raw bridge, source split/model/physics/represented/ABI/admission identity; F9 verificou as seis metadata-only contra os seis archives originais RVT05 Q01 (receipts independentes aceitos). Subset source_identity e progress final inteiro exatos por seed, contagens históricas 40 updates/960 clocks/81 teachers/66816 origins/286 chunks. Active/tail1534/62 seeds0/17/7, 1535/63 seeds9/23/41, 24×80=1920 tentativas. Não inferir mask IDs/hash nativos de seis antigas receipts sanitizadas; actual labels e IDs serão verificados gate F9 antes de train, não substituir por CPU. Actor Network6-14-14-2 P338 spawn[1] RNG consume init original, 80 ordens pós-init U32 stream por epoch, hashes completos, no raw retained. Independente geração metadata em CPython conferida com histórico, sem treino/quality:

| Seed | Active/tail | SHA256 concat order bytes (80 epochs) |
|---:|---|---|
| 0 | 1534/62 | 853646bcb381b2479dbbef61a6c1f0c1f83d2641ed16ea27eb875c9b4a586a01 |
| 9 | 1535/63 | 5b83d0f5684dc90dfc954f971fb8008a13d0f4a6d01327da62a2123d28c29d10 |
| 17 | 1534/62 | a134566be3e8052964bbf6190bef902696ad49fdf1c83949435aabd89f094774 |
| 7 | 1534/62 | 7d659270e8b995318533f405756d7deef71ac87d69d52395ac08b225d83a4b0d |
| 23 | 1535/63 | 88e5186ca45204607faa7fc095d36b2a3ac90f3c50024d8ea76e3197aa13ad80 |
| 41 | 1535/63 | 294dc8212b6b0d21d194ed48e92874dfeb3152b26644acfb2e6388d8b9f68d66 |

Produtor Node Pyodide2.0.2 real metadata-only confirmou all six actual F1 descriptor clock0 e 480 ordens idênticas ao CPython, tokens fechados; pins metadata fixture SHA8cc7dcd5dfe1d4a989df256a3240c75cc5bafbccd35ebccdf69bec45e1d4297c e Node log SHAd6e6d267df28cf0b9c163057b63a5a2a0296b9898e5a44bd54f39d904fe71578. Metadata helper exato inalterado desde log, sem actor/critic treino ou quality. F9 verificou source e resultado relatado, não claim replay Node independente nesta WP. F9 independentemente fez metadata comparativa seis originais e all hashes.

Mesma matemática R2 actor_r_batch e Adam genérico, nova guarda privada clock≤1920, skip all-zero não altera p/m/v nem relógio, strict ReLU e tanh clip, raw64/represented64/ordered32 same-snapshot todos sobre labels GPU efetivos no futuro, não realimentar GPU. Amostras 1/62/63/64 úteis em teste unitário e relógio7/anterior, cap guard clock1920, cancel antes de replay e malformed teacher; nenhum full R80. Referência primária stock CPU independent own fresh critic/teacher (caller F9 proof), exige exact histórico p64 pin seis seeds, fresh p64 TOL64 original, digest interno, exact 40/960/81 work/ordinais/active/evals, inputs e final frozen digest. Nunca inventa Pyodide hash além seed0; guardas de produto intactas. Stock refit chama matemática existente train_harmonic_vi com R=1, pretrain80/refinement0, actor-mode derivado separado, no retune. Same-label offline replay helper diagnóstico secundário somente, não qualidade primária.

Revisão F9 exigiu e comprovou antes da versão final: disjoint split64 e split32, todos starts físicos fixos, no fallback/None para atores, finite complete admissible, arrival/cost finite, outside/exits0, report state/action maxima e max_distance. Zero negative exige todos finite/complete e motivo válido, pelo menos um relevante domain_exit/arrival_timeout e actual failure; em final seeds usar quatro heldouts. Adversário unitário fake observation_complete com stay falso não satisfaz elegibilidade, retorna ND/trivial_zero. CPU actor primário deve ser elegível, GPU todos reached/stayed/admissible/window, median/max cost≤1.05×CPU+.18; sem exigir bitwise trajectory. Todos esses critérios já estavam congelados; nenhum resultado real observado. Não inferir qualidade de R2 critic enumeration ou same-label replay.

## Literal e resultados

```sh
python scripts/project_governance.py && python scripts/check_python_format.py && python -m pytest -q tests/unit/f6/test_webgpu_rva_r80_reference.py tests/unit/f6/test_webgpu_rva_reference.py
```

Root exact source governance462/416/33, format470/Ruff, estrutural18/18 pass. Produtor literal final34/34 38.80s, F9 independente literal mesmo candidato34/34 39.26s, todos 16 R2 históricos e 18 novos incluindo seis metadata profiles, 480 ordens, same-snapshot sample, cap, zero skip, malformed/cancel e adversário synthetic classifier. F9 source review também inclui restrições de identidade/custódia e numerical contract. Sem full R80 training, actual actor rollouts, output/quality de piloto ou heldout, native/hardware.

## Disposição

Aceite independente apenas oracle/structural RVA07A, permite B/F1 envelope e C/F7 posterior conforme deps. Gate pleno RVA07 separado exige novo prereg por source, seleção pilots antes heldouts, actual same-device training e all1920 batches por célula, independent stock CPU actor quality, no substitute labels e critérios originais. Sem reclassificação, retune ou extensão baseada em resultados parciais. Actor quality e physical speed ND, sem Auto/produção/PH04/EPI/MEPI/stable.
