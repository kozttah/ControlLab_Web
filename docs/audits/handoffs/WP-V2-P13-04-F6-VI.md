# WP-V2-P13-04-F6-VI · Parecer F9

Aceite do porte em Rust (`src/vi.rs`, `cl_vi_rk4_batch`) da integração RK4 em lote, custo por trapézios (tempo mínimo e quadrático com termo temporal), máscaras de domínio/alvo, composição harmônica estável e seleção gulosa determinística para a VI harmônica (Fase 13, Etapa 2).

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | `rust/src/vi.rs` implementa `rk4_step_and_cost`, `rk4_batch`, `harmonic_compose` e `select_best_candidate` em `f64`, preservando verificação de domínio em cada estágio RK4 intermediário e contato no contorno do passo. |
| 2. | Custo trapezoidal no passo macro (`0.5 * dt * (L(x0, u) + L(x_next, u))`) e custo de tempo mínimo (`L = 1`) batem com `MeshlessModel.transition` dentro de `1e-12` em estados e custos. |
| 3. | Composição harmônica `(z + g*(1-z))/(1 + g*(1-z))` e desempate determinístico por tolerância preservam estabilidade próxima de `z = 1` e reprodutibilidade. |
| 4. | `tests/unit/f6/test_optimal_rust_vi.py` valida paridade Rust vs Python em tempo mínimo e custo quadrático com parcela temporal positiva, além de VI só-crítico com Gauss–Newton ligado e desligado. |
| 5. | Alterações restritas a `control_lab/optimization/optimal_control/rust/`, `control_lab/optimization/optimal_control/rust_bridge.py`, `tests/unit/f6/test_optimal_rust_vi.py`, `docs/audits/handoffs/WP-V2-P13-04-F6-VI.md` e `PROJECT_STATE.json`. |
| 6. | Executados `cargo test --locked` (4/4), `cargo build --locked --release --target wasm32-unknown-unknown` (0,27s) e `pytest -q tests/unit/f6/test_optimal_rust_vi.py` (4/4, 0,95s). |
| 7. | Caminhos Python vetorizados (`1cdf914`) e Fase 12 preservados intactos. |
| 8. | Todos os comandos oficiais de `WP-V2-P13-04-F6-VI` aprovados com saída 0. |
| 9. | O porte da etapa VI não cobre ainda o refinamento do ator (`WP-V2-P13-05-F6-ACTOR`) nem o método com malha (`P13-06`/`P13-07`). |
| 10. | Nenhuma dependência externa adicionada ao `Cargo.lock`. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: `81df36a55d219fd7eec12285c19ea939c1d9cab1`.
- Data (UTC): 2026-12-20.
- Veredito F9: `accepted`.
