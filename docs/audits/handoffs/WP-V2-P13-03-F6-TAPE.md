# WP-V2-P13-03-F6-TAPE · Parecer F9

Aceite do interpretador topológico genérico e diferenciação reversa em `f64` na crate Rust (`control_lab/optimization/optimal_control/rust/`) com alvo nativo (`rlib` + `cdylib`) e WebAssembly (`wasm32-unknown-unknown`, 42 KB), `Cargo.lock` determinístico e paridade verificada contra `ReverseTape` em Python.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | Crate `optimal_control_rust` (zero dependências externas) implementa `src/tape.rs` com `Tape` e `TapeWorkspace` reutilizável em `f64`, suportando todos os 25 opcodes do contrato `optimal-rust-ir/1.0`. |
| 2. | Acumulação de adjuntos em subexpressões compartilhadas, guarda de ramos inativos (`0 * inf` bloqueado), derivadas de `abs`/`sign` na origem = 0, expansões de Taylor de `sinc_rad`/`cos1m_div_u` e recusa fail-closed de ciclos, domínio inválido e derivada não finita. |
| 3. | Um único binário compilado executa modelos distintos via grafo topológico validado (`cl_tape_eval_vjp`), sem executar texto livre. |
| 4. | `tests/unit/f6/test_optimal_rust_tape.py` comprova paridade contra `ReverseTape` dentro das tolerâncias congeladas (`tape_value_abs=1e-12`, `tape_vjp_abs=1e-11`, `tape_vjp_rel=1e-10`) em todos os 25 opcodes e dois modelos distintos. |
| 5. | Alterações restritas a `control_lab/optimization/optimal_control/rust/`, `control_lab/optimization/optimal_control/rust_bridge.py`, `tests/unit/f6/test_optimal_rust_tape.py`, `docs/audits/handoffs/WP-V2-P13-03-F6-TAPE.md` e `PROJECT_STATE.json`. |
| 6. | Executados `cargo test --locked` (2/2), `cargo build --locked --release --target wasm32-unknown-unknown` (0,28s, 42 KB) e `pytest -q tests/unit/f6/test_optimal_rust_tape.py` (2/2, 1,11s) + `ruff==0.11.13`. |
| 7. | Nenhuma regressão em contratos ou caminhos Python existentes (que permanecem como referência padrão). |
| 8. | Todos os comandos oficiais de `WP-V2-P13-03-F6-TAPE` aprovados com saída 0. |
| 9. | O interpretador genérico não substitui ainda VI, ator, Howard, transporte ou integração no Worker (cobertos em P13-04..P13-11). |
| 10. | `Cargo.lock` com zero dependências externas garante reprodutibilidade offline em CI. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: `d4a94c27a45f0ebe82b4b261d9e770200751defe`.
- Data (UTC): 2026-12-20.
- Veredito F9: `accepted`.
