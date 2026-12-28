# Handoff F6 — WP-P13-WG-RVC01-F6-C-ORACLE

- Base: main `34e2ad68b1c10f271a3a7d28d24dc8c2724110e7`, tree `cded81ac4261245953aa755aacef9b270454ea36`. Dependencies RVB01/RVB06 accepted.
- Scope: experimental private CPU oracle for generic Q01 six-state coupled ring, seeds 0/9, frozen critic/teacher, unit cost, box, no GN. Pretrain 2 epochs, refinement 0; weights C=1 or R=B=C=1; no training executed by the new tests, no native/hardware/performance/quality result, no public or Auto route.
- Allowed source: `control_lab/optimization/optimal_control/webgpu_rva_c_reference.py` (SHA256 `f5f4e2cb7fe7b0fbc605c36e2dba02324347d4dc1224dfac78ba9c553d523b7f`; git blob `b7939676d4c4e608f6c735d8caa87f6b74ecfbc7`).
- Allowed tests: `tests/unit/f6/test_webgpu_rva_c_reference.py` (SHA256 `b38bfe2c0e156d27abf622fe08f36c47c0f4e627f7671eac0e9fc8c74b0996da`; git blob `8e7bee9394904d5427622224ba05d89b274357ed`).
- No historical source, fixture, contract, test, production route, EPI, GPI, stable or PROJECT_STATE modification.

## Mathematical and data contract

For each minibatch of up to 64 original origins, the current actor holds its bounded action, independently evaluating the admitted dynamics graph with one RK4 step per sample. Include each nonterminal origin **before** attempting the hold, even if that hold is invalid. Stop for invalid hold, endpoint contact, or H=16; sort origin-major with stable time. No critic or reverse gradient determines continuation. Invalid successor is a sentinel equal to the origin, never a subsequent sample and not a claim about exact exit geometry. Record commands, validity/terminal flags, destination, domain/target margins and actor kink margin. Empty visits return exact empty arrays; the undefined zero-denominator loss is rejected rather than replaced by zero.

On detached visited states, compute q using the already accepted independent harmonic score/RK4 adjoint, including invalid q=1/du=0 in the actual mean and unit-cost target contact. C uses physical action VJP scaled by the action half-range and divided by the **actual** number of visits (1..1024); never BPTT, no derivative of sample distribution or event tests. The C term exposes loss, invalid count, value and unweighted gradients/norm. R and B reuse accepted independent oracle on original minibatch only; combine in R,B,C order with absolute weights 1. Exactly one functional Adam, skipped on exactly zero total gradient, with old moments/variance/clock untouched. `c_snapshot_oracles` returns raw64, represented64 and ordered32 same-snapshot independent visit trajectories and optional separately evaluated actual visit array for local detached VJP evidence. Supplied actual visits never replace independent trajectory roster. External independent gate must seal teacher/native source and compare membership, order and branch witnesses, not treat local VJP as trajectory validation.

## Checklist (CL-DIR-001 Appendix E)

1. New internal functions are directly exercised by CPU tests; no public schema; F1/F7/F9 handoff. New native contract is a future package.
2. Per-term values, gradients, count, invalid flags, actor/hold witnesses and explicit input/empty-denominator validation. No claim of certified closed-loop behavior.
3. Analytic independent graph/RK4/VJP plus fixed detached-set finite differences, terminal/invalid/zero/horizon/tail canaries; no optimization.
4. Independently compare with scalar and batched stock visited_states, one_step_terms, combine and one Adam, using identical frozen critic/teacher and current actor. TOL64 atol 1e-10 rtol 1e-8, TOL32 atol 1e-5 rtol 1e-4; no tolerance relaxation.
5. Only two new source/test paths and this authorized handoff; reuse historical fixture loader without changing pins or expected values.
6. CPython local oracle and stock comparison. No new Pyodide/native run; future independent gate required before any browser claim.
7. No schema/product changes, no public migration needed.
8. Literal command from PROJECT_STATE: `python scripts/project_governance.py && python scripts/check_python_format.py && python -m pytest -q tests/unit/f6/test_webgpu_rva_rb_reference.py tests/unit/f6/test_webgpu_rva_r80_reference.py tests/unit/f6/test_webgpu_rva_reference.py && python -m pytest -q tests/unit/f6/test_webgpu_rva_c_reference.py`. OPENBLAS_NUM_THREADS=1, OMP_NUM_THREADS=1. Result: governance 473 packages, 430 accepted, 33 corrective; format gate 1982 legacy blocks across 141 files, 508 strict files PASS; historical RB/R80/R2 53 passed (39.76 s), new C 14 passed (14.29 s); Ruff check PASS.
9. Private experimental reference only; no UI route or physical timing.
10. Known limits: exact Q01 roster and 1-step unit-cost hold only, two short diagnostic epochs prospectively; no D/E, BPTT, GPI, LQR, general models, native execution or quality claim. Near quantization branches require independent exact discrete comparison/declared guard in future native gate. No new full training or held-outs.

Disposition: candidate delivered to Maestro/F9, not accepted by producer. F9 must issue independent disposition and Maestro alone publishes.

### Parecer independente F9 — ACEITO

Data UTC: 2026-12-28. Base auditada `34e2ad68b1c10f271a3a7d28d24dc8c2724110e7` / árvore `cded81ac4261245953aa755aacef9b270454ea36`, checkout detached próprio. Somente três adições permitidas; hashes do código e teste exatamente os acima, handoff original F6 SHA256 `e702a254a3a01cd78d76e9f54dc59c28321458b3fdf18dd7a34a19d1abce5049` preservado como prefixo. A F9 não alterou código científico ou teste produtor. Verificou que os 273/273 hashes do manifesto A5 permanecem idênticos (inclusive os métodos R/B/RB e witnesses anteriores). Nenhum dado de dispositivo móvel.

### Checklist de QA independente

| Item | Evidência independente | Parecer |
|---:|---|---|
| 1 | API privada CPU C e RBC com parâmetros, estados, shapes e dtype validados; nenhum contrato público. | Conforme |
| 2 | Visitas origin-major/tempo estável, flags, comandos e sucessores explícitos; cap 64×16, guard da divisão vazia. | Conforme |
| 3 | Referência RK4 forward separada do crítico, gradiente analítico no conjunto destacado, FD e casos de fronteira/zero. | Conforme |
| 4 | F9 executou stock independente em novos snapshots sintéticos Q01 seed0/9, C e RBC, resultados abaixo. | Conforme |
| 5 | Três caminhos permitidos, nenhuma modificação de fixture, fontes ou testes históricos; F9 separada. | Conforme |
| 6 | Literal do pacote executado localmente em CPython, sem Worker/GPU nesta etapa. | Conforme ao escopo |
| 7 | Sem DTO público/migração. | N/A |
| 8 | Governança 473/430/33, formato 508 estritos, 67/67 testes e Ruff. | Conforme |
| 9 | Experimento privado CPU somente, sem desempenho/hardware/produto/Auto. | Conforme |
| 10 | Vazio rejeitado; gradiente exatamente zero não atualiza Adam; nenhum BPTT/D/E, nenhuma inferência de solução ótima. | Conforme |

### Verificação numérica independente

A F9 criou seus próprios snapshots de parâmetros ator/crítico sintéticos fixos e estados legais Q01 de seis dimensões, seed0/9, com 11 origens por semente incluindo alvo inicial, fronteira inválida e casos mistos. Nenhum treino ou nova seleção gulosa foi efetuado. O método escalar stock `visited_states` e `one_step_terms`/`combine` com `adjoint_problem_score` foram comparados com a referência proposta, mantendo o mesmo snapshot. Seed0: 99 visitas, 8 holds inválidos e 2 terminais; seed9: 109 visitas, 6 inválidos e 1 terminal. Alvo inicial excluído, cada origem mantém passos consecutivos, invalid/terminal interrompem visitação. C e RBC avaliados nos dois casos, C-only contém apenas C e RBC contém R,B,C, sem D/E. As referências representam a amostragem detached, não um gradiente por toda a trajetória; C não reaproveita o hinge de B. O gradiente VJP C usa divisão pelo Nvisitado efetivo, com flags/valor harmônico originais.

Erro máximo visitação versus stock `1.1102230246251565e-16`, gradiente combinado `5.551115123125783e-17`, FD central no conjunto de visitas fixado (dois vieses por semente, quatro componentes, ramo válido/terminal igual nas perturbações) `6.159647097936372e-11`, e parâmetros/momentos/variâncias após **uma** atualização Adam `6.938893903907228e-18`. Uma origem não vazia alcançando o endpoint terminal teve gradiente exatamente zero e preservou parâmetros, antigos momentos, variâncias e relógio. Minibatch apenas de alvos iniciais produziu zero visitas e recusou a perda indefinida. Oráculo prospectivo raw64/represented64/ordered32 e a comparação local em visitas nativas futuras são separadas; não usar a comparação local como substituto da validação de trajetória.

## 5. Resultado e escopo do aceite

Literal aprovado pelo F9: governança 473 pacotes/430 aceitos/33 corretivos, formato 508 arquivos estritos e 1982 blocos legados em 141 arquivos, 53 históricos + 14 novos testes = 67/67, Ruff sem cache passou. A auditoria independente adicional acima não treinou redes nem executou uma política fechada para qualidade. Nenhum dado móvel ou medição física. Sem contrato/produto, Worker nativo, hardware, desempenho, garantia de convergência/qualidade, GPI, stable, EPI/MEPI ou Automático. Os próximos contratos, kernels e gate C short exigem WorkPackages prospectivos, não são cobertos por este aceite.

- Revisor independente: F9.
- Commit SHA auditado: `46cc4bb56620e763ecd5edc59a2cb6d791579358`.
- Data (UTC): 2026-12-28.
- Parecer F9: accepted.
- Escopo: `private_q01_cpu_detached_C_RBC_oracle_visit_order_fixed_set_stock_fd_single_adam_no_native_training_hardware_speed_quality`.
- Identidade científica auditada: base + dois blobs exatos de código e teste registrados no início do documento. O Maestro deve publicar primeiro o candidato PENDING (código, teste e o presente handoff com parecer), confirmar SHA remoto e usá-lo em `assessed_commit` na transição de estado; contabilizar aprovação uma única vez. Sem qualquer autorização automática a release, fase nova ou alteração de critérios.
