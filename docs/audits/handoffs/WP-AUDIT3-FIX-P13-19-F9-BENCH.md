# WP-AUDIT3-FIX-P13-19-F9-BENCH · Parecer F9

Aceite da medição de paridade e desempenho de ponta a ponta (nativo, WASM real em Chromium e E2E de seleção/manifesto), encerrando o achado `P13-6`.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | `tests/wasm/test_rust_worker_execution.py` executa `cl_transport_uniform -> cl_howard_solve` no binário real `optimal_control_rust.wasm` servido por HTTP em Chromium (Playwright), verifica paridade `atol=1e-12` contra Python e comprova falha fechada (`WASM_FORCED_EXECUTION_FAILED:HTTP_404`) quando o `.wasm` é removido em modo forçado. |
| 2. | `tests/performance/test_rust_full_pipeline.py` executa pares alternados quentes em malha uniforme, refinamento adaptativo e treino sem malha 6D (sementes 0 e 1) comprovando chamadas Rust reais e paridade numérica. |
| 3. | `tests/e2e/test_rust_engine_selection.py` valida `release-manifest.json` (`wasm/optimal_control_rust.wasm`, SHA-256 `ddd108d4...`), seletor `#optimal-engine-select` (`Python`, `Rust/WASM`, `Automático` conservador), HTTP 200 de `./wasm/optimal_control_rust.wasm` e layout móvel `390x844`. |
| 4. | Dados brutos, medianas, IQR, hash do binário, comandos e decisão conservadora por perfil registrados em `docs/audits/BENCHMARK_FASE_13_RUST_WASM_2026-12-20.md`, distinguindo claramente medição nativa, WASM isolado e jornada completa (sem reutilizar números do piloto anterior). |
| 5. | Alterações restritas a `tests/wasm/test_rust_worker_execution.py`, `tests/performance/test_rust_full_pipeline.py`, `tests/e2e/test_rust_engine_selection.py`, `docs/audits/BENCHMARK_FASE_13_RUST_WASM_2026-12-20.md`, `docs/audits/handoffs/WP-AUDIT3-FIX-P13-19-F9-BENCH.md` e `PROJECT_STATE.json`. |
| 6. | Executados `python -m pytest -q tests/wasm/test_rust_worker_execution.py tests/performance/test_rust_full_pipeline.py tests/e2e/test_rust_engine_selection.py` (3/3, 4,61s) e `ruff==0.11.13`. |
| 7. | Python mantido como padrão conservador em todos os perfis sem evidência física pareada. |
| 8. | Todos os comandos oficiais de `WP-AUDIT3-FIX-P13-19-F9-BENCH` aprovados com saída 0. |
| 9. | Reauditoria independente, atualização documental e fechamento da Fase 13 pertencem ao pacote final `WP-AUDIT3-FIX-P13-20-F9-CLOSE`. |
| 10. | Zero testes pulados (`skipped`) e nenhuma dependência externa adicionada. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: `4eab91ec800b869c922efff1adb8638278616a57`.
- Data (UTC): 2026-12-20.
- Veredito F9: `accepted`.
