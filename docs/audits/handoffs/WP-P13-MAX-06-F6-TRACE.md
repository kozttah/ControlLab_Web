# Handoff — WP-P13-MAX-06-F6-TRACE

Implementação da proposta Gauss–Newton completa da GPI convencional em Rust (`cl_gpi_gn_propose_batch` e `cl_critic_mlp_forward_batch` em `control_lab/optimization/optimal_control/rust/src/gpi_gn.rs`) e instrumentação disjunta de trace (`gpi_trace_breakdown`) em `meshless_gpi.py`, `conventional_gn_batch.py`, `gpi_batch.py`, `ellipsoid_gpi.py` e `rust_bridge.py`.

## Escopo e limitações explícitas
- Escopo estritamente F6 nativo + crate Rust compilável para `wasm32-unknown-unknown` (0 warnings); sem alteração em Worker, RPC público, `.ctrlab`, UI ou política `Auto`.
- Ativação estritamente opt-in (`conventional_gn_full_proposal=True` + `gpi_gn_propose_fn` obrigatório, fail-closed na ausência; `trace_breakdown=True` opcional).
- Cobertura parcial publicada honestamente: `full_capability_signed` permanece `False` enquanto seleção de incumbente e callbacks de transição atravessam o host Python (e também em custo simbólico/quadrático host, terminal LQR ou cancelamento `incomplete_cancelled`), conforme `docs/architecture/FASE_13_RUST_MAX.md` (linha `06-F6-TRACE`).

## Evidências de execução (commit `d5e82b6b354dd12ed344b53679537d502316d310`)
- `git show --stat d5e82b6b354dd12ed344b53679537d502316d310`: 8 arquivos estritamente em `control_lab/optimization/optimal_control/` e `tests/unit/f6/`.
- `ruff check` + `python3 scripts/check_python_format.py`: PASS (`400 files pass strict Ruff format --check`).
- `cargo test --locked --manifest-path control_lab/optimization/optimal_control/rust/Cargo.toml`: `12 passed; 0 failed`.
- `cargo build --locked --release` (nativo e `--target wasm32-unknown-unknown`): sucesso com `0 warnings`.
- `python3 -m pytest -q tests/oracles/test_broad_exception_audit.py tests/unit/f6/test_rust_cov_adapt.py tests/unit/f6/test_rust_cov_gpi.py tests/unit/f6/test_rust_cov_loss.py tests/unit/f6/test_rust_cov_sim.py`: `69 passed`.
- `python3 -m pytest -q tests/unit/f6/test_rust_cov_gpi.py -k rust_max_trace`: `12 passed`.
- `python3 -m pytest -q tests/unit/f6/test_rust_cov_gpi.py -k rust_max_gpi_gn_full_proposal`: `10 passed`.

## Checklist de aceite (Apêndice E)

| Item | Critério | Evidência | Veredito |
| --- | --- | --- | --- |
| 1 | API e contrato ABI | `cl_gpi_gn_propose_batch` e `cl_critic_mlp_forward_batch` (ABI `extern "C"` compatível com `wasm32`, 0 warnings) com validação fail-closed de shapes em `rust_bridge.py`. | CONFORME |
| 2 | Status, diagnósticos e proveniência | `gpi_trace_breakdown` com timers mutuamente disjuntos (`rust_kernel_ns`, `rust_gn_proposal_ns`, `classification_cost_ns`, `callbacks_ns`, `diagnose_ns`, `host_gn_j_solve_ns`), `gn_proposal_mode` explícito e `full_capability_signed=False`. | CONFORME |
| 3 | Testes analíticos | Testes analíticos em `gpi_gn.rs` (stencil unilateral recortado, `expit`) e `test_rust_cov_gpi.py` (Jacobiana 2D posto-1 singular com damping LM vs `np.linalg.solve`, empates e backtracking). | CONFORME |
| 4 | Confronto independente | Paridade verificada contra `meshless_greedy.greedy_action` escalar em todos os casos de borda (incluindo cruzamento terminal com `has_logit=True` em caixa e elipsoide `"zero"`, saturação, saída unilateral de domínio, erros de `logit`, 2-tuplas) e treino GPI caixa 6/12/20D + elipsoide. | CONFORME |
| 5 | Isolamento de ownership | Exatamente 8 arquivos em `control_lab/optimization/optimal_control/` e `tests/unit/f6/`; sem edição em fixtures/oráculos/Worker/Auto; `test_broad_exception_audit.py` verde. | CONFORME |
| 6 | CPython e build WASM | Suítes F6 CPython (`69 passed`, `12 rust_max_trace`, `10 rust_max_gpi_gn_full_proposal`), `12/12 cargo test` e build `wasm32-unknown-unknown` verdes; integração no Worker pertence ao `WP-P13-MAX-07-F7-TRACE`. | CONFORME |
| 7 | Migração de schema | Sem alteração de schema público, RPC, `.ctrlab` ou Auto neste pacote F6. | N/A |
| 8 | Evidências e logs | Comandos oficiais do `acceptance_cmd` e build `wasm32` executados integralmente sobre `d5e82b6b354dd12ed344b53679537d502316d310` e registrados neste handoff. | CONFORME |
| 9 | Classificação experimental | Proposta completa exige opt-in explícito (`conventional_gn_full_proposal=True` + `gpi_gn_propose_fn`) com recusa fail-closed na ausência; nenhuma alteração de UI ou Auto. | CONFORME |
| 10 | Limitações e mensagens de falha | Cobertura parcial documentada (`full_capability_signed=False`), `ValidationError` fail-closed na ABI e `numerical_refinement_failure` tipado em falhas de `logit`. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 (`f9-integration-qa`), distinto da autoria F6 (revisão científica/estática independente sobre o commit auditado com execuções de shell atestadas no host após resolução dos 5 achados da primeira rodada).
- Commit SHA auditado: d5e82b6b354dd12ed344b53679537d502316d310
- Data (UTC): 2026-12-26
- Veredito F9: accepted
