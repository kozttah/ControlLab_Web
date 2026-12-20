# WP-AUDIT3-FIX-P13-12-F6-HOWARD · Parecer F9

Aceite da correção de avaliação, critério de parada, warm start adaptativo e histórico de Howard em Rust (`src/howard.rs`, `src/lib.rs`, `rust_bridge.py`), encerrando o achado `P13-1` da auditoria da Fase 13.

## Reprodução do contraexemplo antes da correção

Na revisão `95f0536`, o oscilador 2D (`9x9`, 3 ações, `dt=0.125`, `cost=1+x^2+0.1*u^2`) reproduziu exatamente o achado `P13-1`:
- `max_pi=1`: `max |ΔV| = 0.3189731794`, `32/81` ações distintas.
- `max_pi=2`: `max |ΔV| = 0.0986863034`, `7/81` ações distintas.
- `max_pi=100`: `max |ΔV| = 3.9801283380e-09`, `0/81` ações distintas.

Após a correção:
- `max_pi=1`: `max |ΔV| = 0.0`, `0/81` ações distintas, `fixed_residual = 5.471041397697718e-10`, `bellman_residual = 0.20545689786079008` (idênticos ao Python).
- `max_pi=2`: `max |ΔV| = 0.0`, `0/81` ações distintas, `fixed_residual = 5.749206666294526e-10`, `bellman_residual = 0.07409541215300175` (idênticos ao Python).
- `max_pi=100`: `max |ΔV| = 0.0`, `0/81` ações distintas, `fixed_residual = bellman_residual = 6.333219504384147e-10` (idênticos ao Python).

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | `howard.rs` agora retorna o envelope inferior `v` (sem média com `upper`), calcula `fixed_residual` apenas sobre `v` em loop `0..=max_vi`, aplica desempate `TIE_REL * prev.max(best)` sobre o mínimo exato, exige `changed == 0 && bellman_res <= tol` para `Converged`, não avança nem reavalia ao atingir `max_pi`, suporta `initial_values` com verificação de suporte e distingue `fixed_residual` de `bellman_residual` no histórico por iteração. |
| 2. | `cl_howard_solve` em `lib.rs` e `solve_howard_native` em `rust_bridge.py` expõem `initial_values`, `fixed_residual`, `bellman_residual`, `changed_actions` e `history` completo por iteração. |
| 3. | `tests/unit/f6/test_rust_howard_limits.py` valida paridade exata contra `solve_policy` em: contraexemplo do oscilador (`max_pi=1,2,3,100`), limite de iterações de valor (`max_vi=1,3,10`), nós inalcançáveis cravados em `1.0`, warm start adaptativo aceito e rejeitado, empate numérico e ciclo sintético. |
| 4. | Testes Rust em `howard.rs` incluem `stops_at_policy_iteration_limit_without_extra_eval`. |
| 5. | Alterações restritas a `control_lab/optimization/optimal_control/rust/src/{howard,lib}.rs`, `control_lab/optimization/optimal_control/rust_bridge.py`, `tests/unit/f6/test_rust_howard_limits.py`, `docs/audits/handoffs/WP-AUDIT3-FIX-P13-12-F6-HOWARD.md` e `PROJECT_STATE.json`. |
| 6. | Executados `cargo test --locked` (10/10), `cargo build --locked --release --target wasm32-unknown-unknown`, `python -m pytest -q tests/unit/f6/test_rust_howard_limits.py tests/unit/f6/test_optimal_rust_howard.py` (5/5) e `ruff==0.11.13`. |
| 7. | `control_lab/optimization/optimal_control/policy.py` permanece intacto como referência executável. |
| 8. | Todos os comandos oficiais de `WP-AUDIT3-FIX-P13-12-F6-HOWARD` aprovados com saída 0. |
| 9. | Contrato de seleção e proveniência por etapa pertence ao próximo pacote `WP-AUDIT3-FIX-P13-13-F1-CONTRACT`. |
| 10. | Nenhuma dependência externa adicionada ao `Cargo.lock`. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: `95f0536185d31b687b2f5e0e85359a43a5998b64`.
- Data (UTC): 2026-12-20.
- Veredito F9: `accepted`.
