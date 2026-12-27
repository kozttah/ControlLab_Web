# Parecer independente F9 — WP-P13-WG-RVA06F-F6-HISTORICAL-R-PORTABILITY

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato revisados | Sim | Teste auto-coletado corrigido prospectivamente, fonte científica e guarda originais intactas. | CONFORME |
| 2 | Status, diagnóstico e proveniência | Sim | RVA06D literal-f1 e CI B-sdp A2 fornecem falha; independente F1/F6/F9 reproduziu diferença de hash BLAS com equivalência numérica. | CONFORME |
| 3 | Testes analíticos prévios | Sim | 9 corpos/decorators históricos AST-idênticos, 14 testes preservados, 2 testes adicionais fresh u40/recusa alternativa. | CONFORME |
| 4 | Confronto independente | Sim | F9 reexecutou 16/16 Haswell e SkylakeX, conferiu fonte pinada e delta exato. | CONFORME |
| 5 | Ownership e expected values | Sim | Somente teste F6 e ADR; fixture compartilhada F1 aceita, nenhuma alteração de produto ou tolerância original. | CONFORME |
| 6 | CPython/Pyodide/Worker | Sim no escopo de referência | CPython ambos cores; F1 Node stock Pyodide histórico independente aceito, nenhum Worker/GPU novo. | CONFORME |
| 7 | Schema e migração | Sim | Sem alteração de schema ou guardas; fixture histórica imutável, recusa estrita alternativa. | CONFORME |
| 8 | Evidências e resultados | Sim | Source/commit/test hashes, literal, testes e CI ordinária B-sdp (success no novo candidato integrado G (detalhes abaixo); a execução inicial 52128895390 falhou em dois testes históricos externos ao F, com 16/16 F aprovados). | CONFORME |
| 9 | Classificação experimental | Sim | Aceite de portabilidade da referência R2 em teste, não execução nativa, qualidade ou performance. | CONFORME |
| 10 | Limitações e falhas registradas | Sim | A1/A2 imutáveis, A3 não executado, R80/PH04/Auto não promovidos, A Python static fora desta frente falhou em rust_bridge. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — integração e QA científica.
- Commit SHA auditado: 2847fbf26292ee71cdda29edaa0533f0ccaf3ce6 (fonte F original 0eeead138b0059427b0b05d0d7ff0540a1364a1e, bytes idênticos)
- Tree auditada: bfb065900c8be66e2db7f326267608995af21482
- Data (UTC): 2026-12-27
- Veredito F9: accepted
- Escopo: somente correção prospectiva da portabilidade do teste F6 de R2, fonte científica histórica intocada, não RVA06/RVA05, R80, hardware, desempenho, Auto, PH04, EPI/MEPI, produção ou stable.

## Origem e evidência concreta

A2 source012c65fc9305c7529648966936c7e0ef7b3e04c1/treee0336561a2cfdb5cf6ac516310f85fc34805d1c3/manifest1896277f98454a00e692edb0ded0c4eda205addf49e3033cd5b9a786f156ae16: run52123757024 prefix literal RC1, sem native. Diagnóstico único RVA06D run52126406630 reproduziu literal-f1 ValidationError, sem native. A CI ordinária de A2 B-sdp job161173867304 run52123594214 explicitou três fixture errors F6 (test_detached_identity_and_exact_work, test_full_same_snapshot_reference_against_actual_stock, test_same_snapshot_comparators), “RVA R: unfrozen critic checkpoint”. Não inferir ISA do runner. F1/F6/F9 reproduziram original stock u40 em CPython NumPy2.3.5/SciPy1.17 OpenBLAS threads1 nos cores Haswell e SkylakeX. Mesmo problema e 40 updates/81 teachers/960 clock/66816 origins/469422 candidatos, todos 81 ordinal/evals/active/masks e inputs idênticos, auditoria same-snapshot original. Hash histórico SkylakeX 860187f7e7baa419746c8ef5c4d186a9bea30a5c4ab69266a4beaddf27459bc6 versus Haswell dffb424cc7faf747bc775220a06009da6ec81bb0fd7697f57404bd1e17f404b6. Max abs5.551115123125783e−16, rel95 F9 2.312548501041997e−15, dentro TOL64 anterior. Haswell alternativa recusada pela guarda legítima. F6 confirmou raw64 teacher score diferença máxima5.55e−17 para crítico fixo canônico; estados/ações e teacher32 iguais. F9 independente quatro trajetórias Q01 enumeração por runtime, todos4/4 reached/stayed/window/admissible, custos [.54,.36,.36,.54], zero0/4, hashes entre os dois críticos iguais dentro de cada runtime (cross-runtime não exigir bitwise).

Evidências independentes F9 canonical.json SHA b7a110961dbcf983d1df4b6f884335079ea71a92a74df08bcb538d99a3470995, haswell.json SHA cd77cf6f481942efe9e4ff255a0f639f0c13b4305df1aec04485806cfe61d6c6, quality-Haswell.json SHA06802851ec3e150fbe0135ee27a02be7133cbc8112540cb2141248e3a91a800c, quality-SkylakeX.json SHA c06a7829c5cc13c6d6b236a0cb1ad99fb69cd0e0125e064002964b316c73932f. Não resultados de treino GPU nem de qualidade ator.

## Fonte e contrato exatos

F9 conferiu 13/13 blobs remotos de commit0eeead13, state fcea66d45986d239f768fc15bfae84ce07d3f5dc, somente dois WPs aditivos e arquivos de teste/ADR. F1 RVA06E já aceito em main e52dcbf86e9a14e5d040b65e07f8b37d0c7e26c4/treefaaf5e9bf3225f2622af0c3f0a35437bf80663fb. F6 fonte científica webgpu_rva_reference.py SHAa9b7dee07c97c2a6a422dd3c8471783a57b186547f6608336fbac5bc59d05549, intacta. Teste novo tests/unit/f6/test_webgpu_rva_reference.py 20230B SHA1e9dfac9c0a253cdc48b2800bc095ab9b5533a830b2ca19b207b3ad3a99bfb18 blob3b454b3780a4aa355033c1c77e9fb115dfb26986, ADR blob eed0f1807458a66342ab07713cbcb81a6b91eba3. F9 comparou bytes do teste histórico SHA11e25fe0eb179a65c637571055d8989d29078b4224ed01fe955a01e39410cde0 blob7b720816887007e0569ce1a2c4cd0dbc168daac8, reconstruiu exatamente em delta 8 spans (posterior sidecar A3), e comparou AST integral dos 9 corpos/decorators/parametrizações, idênticos. Dois novos casos e somente fixtures/provider alterados. Reverse patch do produtor SHA51cc142b1bc63142a168686806c924a87ce241931e15a29a457f3efdc42d090b. Manifests originais intactos nas revisões históricas e na main.

Fixture canônica compartilhada F1 SHA25035b5e9fb2a1fbe529e8a3961865621d97bfa0031e92aacf250f2907cbeb86; p64 bytes SHA58479f5358584c3a98f56697cf11228f62f5ee4655372ff6477536d1b26dcaea idênticos ao stock histórico independente F9. Provider real F6 gera teacher no mesmo runtime com crítico canônico fixo, compara states, active, orders, init, split, evals exatos; raw/f32 comparação adicional TOL64/TOL32; não substitui teacher por labels de outro CPU. R2 usa stock real refit e todas as comparações históricas mais estritas por snapshot, grad, Adam p/m/v, relógio e output intactas. Fresh actual Q01 u40 novo teste usa work/comparação TOL64 e recusa unknown hash; novo canário independente carrega bytes alternate real dffb424… SHA fixture e3a43e585cf11b821eb05744ed4b778915908115c8a923daf92f29714c8da431, exige fora de allowlist e recusa original mesmo em SkylakeX. Não permitir novo hash; não exigir igualdade bitwise cross-runtime quando não garantida.

## Literal e CI

```sh
python scripts/project_governance.py && python scripts/check_python_format.py && python -m pytest -q tests/unit/f6/test_webgpu_rva_reference.py
```

Root exato governança458/411/33, format466 strict, Ruff pass e Haswell integrado161/161 45.18s. F9 independentemente reexecutou literal CPU exato em isolamento com OPENBLAS_CORETYPE=Haswell, OMP/OPENBLAS threads1, 16/16 37.59s, e SkylakeX, 16/16 40.97s. Produtor final V3 ambos cores16/16 38.46s/38.63s logs SHA5e71a709003ed0e6204887062ba0e7c8edcacf6ab06fc9037d771ec974c20114 e 9d90e953d4c7912c021181d082f3c721e2402c1c14fca5a7f38eeceaa1f94864. F1 Node actual stock proof accepted, isolated actual and synthetic source composition; não substitui CI.

CI ordinária push candidate [run52128895390](https://github.com/kozttah/ControlLab_Web/actions/runs/52128895390), B CPython math(sdp_available) job161190818883: success no novo candidato integrado G (detalhes abaixo); a execução inicial 52128895390 falhou em dois testes históricos externos ao F, com 16/16 F aprovados. C/F e B(core_no_sdp) success observados. A Python static job161190818599 falhou fora desta frente por três erros mypy preexistentes em control_lab/optimization/optimal_control/rust_bridge.py:1341/1368 (atribuição None a ndarray float64/signedinteger32). Nenhum desses arquivos foi tocado. Não declarar CI total verde. Sem rerun, nenhuma execução nativa nova deste pacote.


A correção G prospectiva, independente, modificou somente os dois testes externos e seu ADR, sem modificar qualquer byte da fonte F6 RVA06F. F9 verificou diff e 4/4 blobs do commit2847fbf26292ee71cdda29edaa0533f0ccaf3ce6/treebfb065900c8be66e2db7f326267608995af21482, state5ecca138784e0f9f2fda3e6ce50a3d79ee291a1b. O novo CI ordinário [52138405604](https://github.com/kozttah/ControlLab_Web/actions/runs/52138405604) job161221352316 B-sdp SUCCESS. Log independente: 1525 passed, 5 warnings, 930.82s, todos16 testes F aprovados, ambos históricos G e todos demais aprovados. Artifact17987919990 metadata266876B SHAcbc2a6fd1ed6c0074bb0bc02e53de9c592ffed9b8752f60add8748db498c1965, head G confirmado. Log e metadata conferidos; não há alegação de download byte-exato do artifact. B-core/C/E/F success, A/D/G não verdes (não atribuir causa D/G sem receipt). O requisito específico B-sdp foi satisfeito; não declarar CI global verde. G possui handoff separado.

## Disposição

Aceite F restrito à portabilidade de teste após B-sdp ordinário verde no candidato integrado G e aceite independente G; nenhuma promoção do gate nativo. A1/A2 negativos imutáveis. A3 ainda não executado; única oportunidade depende de fonte e gate independentes prospectivos, não deriva deste pacote. Sem novo algoritmo ou claim de GPU/qualidade ator/R80/performance/Auto/PH04/produto/stable.
