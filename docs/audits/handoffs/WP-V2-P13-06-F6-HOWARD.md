# WP-V2-P13-06-F6-HOWARD · Parecer F9

Aceite da iteração de política de Howard em Rust (`src/howard.rs`, `cl_howard_solve`) operando diretamente sobre tabelas de transporte produzidas pelo Python (Fase 13, Etapa 3).

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | `rust/src/howard.rs` importa custos, máscara de admissibilidade, índices, pesos e sucessores terminais uma vez por tabela e implementa BFS reversa para política testemunha, avaliação inferior/superior, melhoria com desempate `TIE_REL = 8 * eps` e detecção de ciclo. |
| 2. | Estados inalcançáveis são fixados exatamente em `1.0` sem perda de precisão; limites de iteração de valor (`ValueIterationLimit`) e de política (`PolicyIterationLimit`) retornam diagnósticos estruturados. |
| 3. | `tests/unit/f6/test_optimal_rust_howard.py` comprova paridade contra `solve_policy` em Python em problemas reais 1D (integrador) e 2D (duplo integrador com estados inalcançáveis), com igualdade exata da política nodal e valores dentro das tolerâncias congeladas. |
| 4. | Exercitado também o limite de iteração de valor (`max_vi=1` -> `value_iteration_limit`). |
| 5. | Alterações restritas a `control_lab/optimization/optimal_control/rust/`, `control_lab/optimization/optimal_control/rust_bridge.py`, `tests/unit/f6/test_optimal_rust_howard.py`, `docs/audits/handoffs/WP-V2-P13-06-F6-HOWARD.md` e `PROJECT_STATE.json`. |
| 6. | Executados `cargo test --locked` (7/7), `cargo build --locked --release --target wasm32-unknown-unknown` e `pytest -q tests/unit/f6/test_optimal_rust_howard.py` (1/1, 0,90s) + `ruff==0.11.13`. |
| 7. | `policy.py` em Python permanece intacto como referência executável e caminho de recuperação. |
| 8. | Todos os comandos oficiais de `WP-V2-P13-06-F6-HOWARD` aprovados com saída 0. |
| 9. | O transporte semi-lagrangiano em Rust pertence ao próximo pacote `WP-V2-P13-07-F6-TRANSPORT`. |
| 10. | Nenhuma dependência externa adicionada ao `Cargo.lock`. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: `b0631d10c09b8b280d0a4d564fd87be1804c3074`.
- Data (UTC): 2026-12-20.
- Veredito F9: `accepted`.
