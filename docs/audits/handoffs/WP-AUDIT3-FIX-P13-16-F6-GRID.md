# WP-AUDIT3-FIX-P13-16-F6-GRID · Parecer F9

Aceite do encadeamento real entre transporte em Rust (`cl_transport_uniform` e `cl_transport_advance`), solver Howard em Rust (`cl_howard_solve`) e refinamento adaptativo nível a nível, encerrando o achado `P13-4`.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | `rust/src/transport.rs`, `rust/src/lib.rs` e `rust_bridge.py` adicionam `advance_nodes_actions` / `cl_transport_advance` / `advance_transport_native` para malhas arbitrárias/adaptativas, complementando `cl_transport_uniform` para malhas cartesianas uniformes. |
| 2. | `transport.py` (`build_transport(..., engine=..., rust_report=...)`) constrói objetos `Transport` imutáveis diretamente a partir das tabelas Rust (incluindo custo simbólico, custo quadrático estruturado e alvo pontual LQR terminal), com recuperação explícita para Python (`picard_failures_<N>_recovered_python`) em qualquer falha de Picard. |
| 3. | `policy.py` (`solve_policy(..., engine=..., rust_report=...)`) consome diretamente o `Transport` gerado pelo Rust e executa `solve_howard_native` com `initial_values`, histórico e critérios exatos do WP-12. |
| 4. | `adaptive.py` (`solve_adaptive(..., engine=..., rust_report=...)`) encadeia transporte Rust + Howard Rust em cada nível de refinamento adaptativo com warm start prolongado. |
| 5. | `tests/unit/f6/test_rust_grid_pipeline.py` valida paridade contra Python em: malha uniforme multi-atuador com sensibilidade à perturbação da tabela (anti-bypass), alvo pontual LQR quadrático, refinamento adaptativo multi-nível (`rust_transport_tables == rust_howard_solves == len(history)`) e dinâmica rígida com falha de Picard recuperada explicitamente em Python. |
| 6. | Executados `cargo test --locked` (10/10), `cargo build --locked --release` + `--target wasm32-unknown-unknown`, `python -m pytest -q tests/unit/f6/test_rust_grid_pipeline.py` (4/4, 1,58s) e `ruff==0.11.13`. |
| 7. | `engine="python"` permanece padrão em `build_transport`, `solve_policy` e `solve_adaptive`. |
| 8. | Todos os comandos oficiais de `WP-AUDIT3-FIX-P13-16-F6-GRID` aprovados com saída 0. |
| 9. | Roteamento dos RPCs de produção no Worker via WASM pertence ao próximo pacote `WP-AUDIT3-FIX-P13-17-F7-ROUTE`. |
| 10. | Nenhuma dependência externa adicionada. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: `85bc6386f4bedb265deef24662e7c50e61cab416`.
- Data (UTC): 2026-12-20.
- Veredito F9: `accepted`.
