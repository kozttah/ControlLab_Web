# WP-V2-P13-10-F9-PARITY · Parecer F9

Auditoria de paridade científica (Python, Rust nativo `f64` e WebAssembly real no Chromium), cargas corrompidas, desempenho pareado alternado e decisão de ativação por perfil para a Fase 13 (Etapa 5).

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | `tests/wasm/test_optimal_rust_parity.py` executa o binário real `optimal_control_rust.wasm` dentro do Chromium (`WebAssembly.instantiate`) sobre uma planta não linear inédita fora da galeria (3 estados, 2 entradas), comprovando paridade contra `ReverseTape` dentro de `1e-12` (valor) e `1e-11` (VJP), além de rejeitar IR corrompido antes da chamada WASM. |
| 2. | `tests/performance/test_optimal_rust.py` executa 5 medições quentes alternadas pareadas (Python vs Rust nativo) em fita 6D (256 linhas) e Howard 2D (`15x15`, 3 ações), validando paridade numérica e tempos limitados. |
| 3. | `tests/e2e/test_optimal_rust.py` comprova que Python permanece como motor padrão, que o fallback `rust_wasm -> python` é reversível sem migração de projeto e que o roundtrip `.ctrlab` em duas etapas permanece íntegro. |
| 4. | Decisão por perfil conforme Matriz de Qualificação (item 4): **Python permanece como motor padrão** em desktop e mobile nesta entrega, registrando explicitamente a indisponibilidade de computador antigo físico e celular físico nesta VM de nuvem para habilitar ativação automática por perfil. |
| 5. | Alterações restritas a `tests/wasm/test_optimal_rust_parity.py`, `tests/performance/test_optimal_rust.py`, `tests/e2e/test_optimal_rust.py`, `docs/audits/handoffs/WP-V2-P13-10-F9-PARITY.md` e `PROJECT_STATE.json`. |
| 6. | Executados `ruff==0.11.13` (`format` e `check`) e `python3 -m pytest -q tests/wasm/test_optimal_rust_parity.py tests/performance/test_optimal_rust.py tests/e2e/test_optimal_rust.py` (3/3 em 1,66s). |
| 7. | Projetos legados e fluxo em duas etapas da Fase 12 preservados sem regressão. |
| 8. | Comando oficial de `WP-V2-P13-10-F9-PARITY`: **3/3 passed** (1,66s). |
| 9. | O fechamento final, revalidação E2E completa e revisão documental pertencem ao último pacote `WP-V2-P13-11-F9-CLOSE`. |
| 10. | Lacuna de hardware físico (desktop legado e celular físico) registrada de forma transparente; chave reversível mantém Python padrão até medições em dispositivos físicos. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: `f378bd95702b150ea9bbc1aecd2c1a9321712322`.
- Data (UTC): 2026-12-20.
- Veredito F9: `accepted`.
