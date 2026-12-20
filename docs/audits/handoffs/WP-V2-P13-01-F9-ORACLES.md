# WP-V2-P13-01-F9-ORACLES · Parecer F9

Aceite exclusivo dos oráculos analíticos e do protocolo de comparação (Python vetorizado, Rust nativo `f64` e WASM `f64`) para a Fase 13 (Migração do motor de controle ótimo para Rust/WASM). Não aprova contratos, biblioteca Rust, Worker ou ativação por perfil.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | `tests/oracles/test_optimal_rust_reference.py` fixa sementes (`0, 1, 2`), tolerâncias justificadas por grandeza (`RUST_PARITY_TOLERANCES`) e oráculos analíticos independentes antes do porte Rust. |
| 2. | Invariante harmônico $H(J)=J/(1+J)$ e composição estável $(z+g(1-z))/(1+g(1-z))$ verificados inclusive na vizinhança de $z \to 1$ sem inversão instável. |
| 3. | Derivadas manuais de subexpressões compartilhadas (`sin`, `cos`, `exp`, `abs` na origem = 0), solução analítica de EDO linear / polinômio RK4 de 4ª ordem, rejeição de borda de domínio (`sqrt`) e desempate determinístico validados. |
| 4. | Sem circularidade: nenhuma saída do motor Rust/Python foi gravada como expected literal; todas as referências são fechadas ou analíticas. |
| 5. | Alterações confinadas a `tests/oracles/test_optimal_rust_reference.py`, `docs/audits/handoffs/WP-V2-P13-01-F9-ORACLES.md` e `PROJECT_STATE.json`. |
| 6. | Executado em CPython 3.12 com `ruff==0.11.13` (`format --check` e `check`) e `pytest`. |
| 7. | Nenhuma alteração de contrato, formato `.ctrlab` ou tolerâncias históricas. |
| 8. | Comando oficial `python3 -m pytest -q tests/oracles/test_optimal_rust_reference.py`: **4/4 passed** (0,87s). |
| 9. | Oráculos de entrada não certificam desempenho ou paridade do binário Rust/WASM (cobertos em P13-03..P13-10). |
| 10. | Tolerâncias congeladas por grandeza: `tape_value_abs=1e-12`, `tape_vjp_abs=1e-11`, `rk4_state_abs=1e-12`, `vi_target_abs=1e-10`, `actor_grad_abs=1e-9`, `howard_value_abs=1e-11`, `transport_weight_abs=1e-12`. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: `a36d7b682541a54ea6d3e2ba5089e6152a20cfa8`.
- Data (UTC): 2026-12-20.
- Veredito F9: `accepted`.
