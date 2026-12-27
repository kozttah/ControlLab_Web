# Parecer independente F9 — WP-P13-WG-RVA06G-F6-CRITIC-FIXTURE-PORTABILITY

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato revisados | Sim | Dois testes históricos, fontes científicas, guardas, allowlist e receita intactas. | CONFORME |
| 2 | Status, diagnóstico e proveniência | Sim | B-sdp anterior deixa dois erros de SHA, ambos corrigidos e aprovados agora; hash alternativo explicitamente observado. | CONFORME |
| 3 | Testes analíticos prévios | Sim | Seis fingerprints históricos exatos em packs imutáveis, fresh actual com TOL64 original e work/qualidade anterior. | CONFORME |
| 4 | Confronto independente | Sim | F9 verifica seis packs e identidade, delta inverso, AST de testes não alterados; PH02+pin8/8 Haswell, full6 produtor e CI ordinário. | CONFORME |
| 5 | Ownership e expected values | Sim | Somente dois testes F6 e ADR, sem fonte de produto; novos packs presos aos hashes previamente aceitos. | CONFORME |
| 6 | CPython/Pyodide/Worker | Sim no escopo CPU | Haswell local e B-sdp real; não novo Worker/GPU. | CONFORME |
| 7 | Schema e migração | Sim | Sem alteração pública, bytes históricos LE imutáveis, hashes canônicos e fresh separados. | CONFORME |
| 8 | Evidências e resultados | Sim | Commit/tree, quatro blobs, seis packs e literal; B-sdp1525/1525. | CONFORME |
| 9 | Classificação experimental | Sim | Portabilidade dos dois testes históricos do crítico, não desempenho, hardware ou qualidade ator. | CONFORME |
| 10 | Limitações e falhas registradas | Sim | A/D/G CI ordinário não verdes, sem atribuição D/G; A3 sem execução, A1/A2 negativos preservados. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — integração e QA científica.
- Commit SHA auditado: 2847fbf26292ee71cdda29edaa0533f0ccaf3ce6
- Tree auditada: bfb065900c8be66e2db7f326267608995af21482
- Data (UTC): 2026-12-27
- Veredito F9: accepted
- Escopo: exclusivamente correção prospectiva de portabilidade dos dois testes CPU históricos Q01, não aceite de RVA06, RVA05, R80, GPU, hardware, desempenho, Auto, PH04, EPI/MEPI, produção ou stable.

## Falha precisa e identidade

CI ordinário anterior run52128895390, commit0eeead138b0059427b0b05d0d7ff0540a1364a1e, job161190818883 B-sdp, 1522 passed, 2 failed em1382.35s. Todos16 testes RVA06F corrigidos passaram. Os dois restantes: test_webgpu_rvi_selective_train_reference.py::test_q01_prospective_full_reference linha282 e test_webgpu_rvt_physical_reference.py::test_actual_python_complete_critic_and_post_timer_quality linha127; ambos assert hash atual dffb424cc7faf747bc775220a06009da6ec81bb0fd7697f57404bd1e17f404b6 contra histórico 860187f7e7baa419746c8ef5c4d186a9bea30a5c4ab69266a4beaddf27459bc6. Artifact17985122324 metadata SHA963b7b151f7c2bf102b68043c8c4897ba1e8467d4fcef68a0b2f033bc25c3545. Não inferir ISA do runner. F9 anteriormente executou fresh stock ambos backends localmente: max p64 abs5.551115123125783e−16, rel95 2.312548501041997e−15, work40/960/81/66816/469422, 81 masks/evals/active e inputs exatos. Quatro trajetórias idênticas entre críticos dentro de cada runtime, 4/4 admissíveis e chegam/permanecem, custos [.54,.36,.36,.54], zero0/4. Não usar esses dados para claim GPU.

F9 conferiu independentes 4/4 blobs no candidato remoto G: state5ecca138784e0f9f2fda3e6ce50a3d79ee291a1b (459/412/33), ADR docs/architecture/FASE_13_WEBGPU_RVA_FIXTURE_CRITIC_PORTAVEL.md blobd5b87992cddf22a0c5558c23a9fe5ab45483ce86, selective blob1ccf1d4dfe8431867690b148f6eb5cd55ed6534c SHAab4a95e585ffed84c78d65a62cb1a6bf58b2ca3fdf4d0563aa36a4dbac5a1139, physical blobafd21fb5e8933f60b249eb270615405ef32fd765 SHAdba405eae6ebfbeff8178b9f6c55831a3e9701ee0abc9eccf310731179b9f697. Originais SHA4573d1b1e05f1f6e6c603fc5c46a7fdfb95a8ea2051b39f1eeb46b7997500284 blobd7a0e1bde0f21281dea94bf20537f66d35f1fed0 e SHAe4f710cd8fe2cfb4665c0ec92eb22155bc720ea93a5d6d466edc7b1c300d8f36 blob204112c716d9533178176ad0c390d272a346f81c. F9 reconstruiu originais exatos com reverse de 6/2 spans, verificou AST: somente duas funções test intencionais diferem, uma função test de identidade adicional, demais corpos/decorators idênticos. Manifests RVT/PREFLIGHT/PH/RVA históricos inalterados, delta prospectivo A3 reverses9 aprovado offline. Nada de código científico ou produto.

## Seis identidades e referência

F6 regenerou os seis checkpoints stock originais no backend canônico, log canonical-six SHA c17b4490c6562bf3ad57d3fbd2a9c2eb77299c93b2a6241e168cadd034e884a4. F9 verificou independentemente os 6 packs LE, 323 doubles finitos, imutáveis, bytes iguais à geração, e assert frozen_critic exatamente contra hashes históricos já preexistentes:

| Seed | SHA histórico do crítico |
|---:|---|
| 0 | 860187f7e7baa419746c8ef5c4d186a9bea30a5c4ab69266a4beaddf27459bc6 |
| 9 | b9d16f29d436c03e98fda29c2b1b5c59a52a4dd5be658c5c46dabc8458aae6eb |
| 17 | 953723a91a6c840d841d3369984c1b45e4ac8b9e4f834e5229f581f6213b667b |
| 7 | 03befea8af8a14a23b88ed3900b60ad691189f60827b7605117da7a7b251c441 |
| 23 | 556be8499d54e5be08287eb79ff0a0bda6725596dce05b02d4126784d64ffe59 |
| 41 | 367255ab882f1d94ef963901417ee84eecbe0d6fcca4b3a81bd03f15fda1e5b8 |

Seed0 compartilha fixture canônica F1, raw SHA58479f5358584c3a98f56697cf11228f62f5ee4655372ff6477536d1b26dcaea. Os outros cinco packs só nos testes, não allowlist. Em cada seed fresh stock real obrigatório e hash recalculado internamente; seis tensores p64 comparados ao pin exato com TOL64 original atol1e−10/rtol1e−8; work 40 updates/960 clock/81 teachers, evals esperados por seed, stop epoch_limit, hash teacher final igual ao atual. Não substitui referência de qualidade: actual production permanece FP64 primário, independent FP64/FP32, census, Adam, trajectory/quality e roster pilotos antes dos heldout inalterados. PH02 preserva toda medição stock e bateria independente post-timer, sem substituição por fixture. Nenhuma alteração de tolerâncias ou matemática.

## Literal, CI e disposição

```sh
python scripts/project_governance.py && python scripts/check_python_format.py && python -m pytest -q tests/unit/f6/test_webgpu_rvi_selective_train_reference.py tests/unit/f6/test_webgpu_rvt_physical_reference.py
```

Root governança/formatação/Ruff no candidato exact pass. F6 literal Haswell selective11/11 394.33s, PH02 e identidade8/8 36.03s. F9 reexecutou independentemente PH02 literal + identidade all-six em Haswell8/8 40.03s, conferiu toda fonte/deltas. Full6 real CI em B-sdp do candidato G [run52138405604](https://github.com/kozttah/ControlLab_Web/actions/runs/52138405604), job161221352316 SUCCESS, log exato independente: 1525 passed, 5 warnings, 930.82s, 16/16 F, 11/11 selective incluindo full six seeds, 7/7 PH02. Artifact17987919990 metadata 266876B SHAcbc2a6fd1ed6c0074bb0bc02e53de9c592ffed9b8752f60add8748db498c1965; identidade workflow head G confirmada. F9 leu logs reais e metadata, não alega download byte-exato do artifact. B-core/C/E/F success; A/D/G falhas externas a este gate, A mypy rust_bridge, D/G logs bounded não atribuir causas. Não declarar CI inteiro verde; requisito específico B-sdp está cumprido.

Aceite independente G restrito ao teste-only, habilita conclusão F em handoff separado. A1/A2 negativos preservados, A3 unspent e exige gate científico privado próprio, não inferir resultado GPU/qualidade ator ou hardware. Stable e demais frentes intocadas.
