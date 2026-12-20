# WP-AUDIT3-FIX-P13-20-F9-CLOSE · Parecer F9 de Encerramento da Fase 13 (Reabertura)

Reauditoria independente dos nove pacotes corretivos (`WP-AUDIT3-FIX-P13-12-F6-HOWARD` a `WP-AUDIT3-FIX-P13-20-F9-CLOSE`) abertos por `docs/audits/AUDITORIA_FASE_13_RUST_WASM_2026-12-20.md`.

## 1. Reauditoria de todos os achados (`P13-1` a `P13-7`)

| Achado | Pacote corretivo | Verificação independente | Estado |
| --- | --- | --- | --- |
| `P13-1` (Paridade de Howard) | `WP-AUDIT3-FIX-P13-12-F6-HOWARD` | Oscilador 2D (`max_pi=1,2,100`) reexecutado em `test_rust_phase13_reopen.py`: `max \|ΔV\| = 0.0`, `0/81` ações distintas, `fixed_residual` e `bellman_residual` idênticos até `1e-15`. | Resolvido |
| `P13-2` (Worker, 5 exports e recarga) | `WP-AUDIT3-FIX-P13-14-F7-ABI`, `WP-AUDIT3-FIX-P13-17-F7-ROUTE` | Sucesso seguido de HTTP 404 na mesma instância invalida estado anterior (`wasm_available=false`, `engine_effective="python"`, `fallback_reason="load_failed_http_404"`). Todas as 5 exportações reais ligadas com `OptimalRustDispatcher`, caminhos relativos da prévia, modo forçado falhando fechado e cancelamento sem retentativa. | Resolvido |
| `P13-3` (Treino sem malha) | `WP-AUDIT3-FIX-P13-15-F6-TRAIN` | `train_harmonic_vi(..., engine="rust_wasm")` executa lotes acelerados reais em `critic_vi` e `actor_refine` com contadores observados > 0, paridade `<= 1e-10` nos pesos e vetorização Python (`1cdf914`) preservada. | Resolvido |
| `P13-4` (Transporte -> Howard -> Adaptativo) | `WP-AUDIT3-FIX-P13-16-F6-GRID` | Tabela Rust entra diretamente em Howard Rust em malha uniforme (multi-atuador e LQR terminal) e em cada nível adaptativo (`rust_transport_tables == rust_howard_solves == len(history)`), com recuperação explícita em Python para dinâmica rígida (Picard). | Resolvido |
| `P13-5` (Contrato, `.ctrlab` e seletor UI) | `WP-AUDIT3-FIX-P13-13-F1-CONTRACT`, `WP-AUDIT3-FIX-P13-18-F8-UI` | Seleção `python`/`rust_wasm`/`auto` nos RPCs e `.ctrlab` (padrão `python` para legados), proveniência por etapa separando disponibilidade de execução comprovada, etapas híbridas, seletor `#optimal-engine-select` e diagnóstico `#optimal-engine-diagnostic` na UI (desktop e mobile 390px). | Resolvido |
| `P13-6` (Benchmark ponta a ponta e modo forçado) | `WP-AUDIT3-FIX-P13-19-F9-BENCH` | Execução real de `optimal_control_rust.wasm` em Chromium com falha fechada (`WASM_FORCED_EXECUTION_FAILED:HTTP_404`) ao remover `.wasm`, e pares alternados quentes documentados em `docs/audits/BENCHMARK_FASE_13_RUST_WASM_2026-12-20.md` (`SHA-256: ddd108d4d7ae6876d12f7cf6b9d502f8a6be9fd4627271dcf017fa9d95fac047`). | Resolvido |
| `P13-7` (Decisão independente e reversibilidade) | `WP-AUDIT3-FIX-P13-20-F9-CLOSE` | Reversibilidade imediata para `Python` demonstrada em código, Worker e UI; decisão por perfil registrada abaixo. | Resolvido |

## 2. Decisão fundamentada de ativação por perfil

- **Desktop (Chromium e Firefox):** **`Python` mantido como padrão** e **`Automático` mantido conservador em Python** (`profileQualifiedForAuto = false`). Motivo: apesar do ganho nativo comprovado em malha (`2,46x`–`13,36x`), não há coleta pareada em Pyodide no hardware físico alvo (PC de 2017) e o modo sem malha em micro-lotes apresentou overhead de fronteira sobre a vetorização NumPy (`1cdf914`). O usuário pode selecionar `Rust/WASM` explicitamente na interface.
- **Mobile (`390px`, Chromium e Firefox):** **`Python` mantido como padrão** e **`Automático` mantido conservador em Python** até coleta pareada com mesma arquitetura e orçamento em celular físico real.

## 3. Fechamento documental (Regra 5)

- **README principal (`README.md`):** atualizado com o resumo da Fase 13 reauditada (seletor de motor, padrão conservador Python, links para auditoria, benchmark e este parecer).
- **Índice documental (`docs/README.md`) e manuais/PDF (`docs/manual/Suplemento_Controle_Otimo_2.0.md`):** sem alteração estrutural de roteiro do usuário final além do seletor opcional já documentado no `README.md` e nos relatórios em `docs/audits/`; PDF não afetado porque o fluxo padrão da bancada permanece em Python.
- **Wiki do GitHub:** sem sincronização direta a partir desta VM (repositório `.wiki.git` não montado no ambiente); registrado explicitamente sem declarar atualização da Wiki como concluída.

## 4. Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | `tests/e2e/test_rust_phase13_reopen.py` revalida independentemente `P13-1`, `P13-2`, `P13-3`, `P13-4`, integridade do manifesto e reversão para Python. |
| 2. | `python3 scripts/build_release.py --verify` confirmou 48 ativos locais íntegros, incluindo `wasm/optimal_control_rust.wasm` (`94235` bytes, SHA-256 `ddd108d4d7ae6876d12f7cf6b9d502f8a6be9fd4627271dcf017fa9d95fac047`). |
| 3. | `python scripts/project_governance.py && python -m pytest -q tests/e2e/test_rust_phase13_reopen.py tests/e2e/test_optimal_control_e2e.py tests/e2e/test_actor_loss_close.py` passou `13/13` em `76,51s` sem skips. |
| 4. | Vetorização Python (`1cdf914`) e treino em duas etapas da Fase 12 (`68c37b9`) preservados intactos. |
| 5. | Alterações restritas a `tests/e2e/test_rust_phase13_reopen.py`, `README.md`, `docs/audits/handoffs/WP-AUDIT3-FIX-P13-20-F9-CLOSE.md` e `PROJECT_STATE.json`. |
| 6. | `ruff format --check` e `ruff check` (`0.11.13`) aprovados. |
| 7. | Branch `stable` e `release/1.0` intocadas; trabalho restrito a `main`. |
| 8. | Todos os comandos oficiais de `WP-AUDIT3-FIX-P13-20-F9-CLOSE` aprovados com saída 0. |
| 9. | Acompanhamento da CI `ControlLab Channel A-G` e publicação da prévia em `/preview/` executados após o push em `main`. |
| 10. | Aceite da Fase 13 (reabertura) registrado com `308/308` pacotes aceitos em `PROJECT_STATE.json`. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: `a2e9125e6b63e3aaae71b5617a22c00e701fc331`.
- Data (UTC): 2026-12-20.
- Veredito F9: `accepted`.
