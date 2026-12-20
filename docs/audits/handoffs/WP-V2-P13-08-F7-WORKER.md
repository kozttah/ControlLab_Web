# WP-V2-P13-08-F7-WORKER · Parecer F9

Aceite do adaptador WebAssembly sob demanda no Worker (`web/worker/optimal_wasm_runtime.ts`) com negociação de ABI (`cl_abi_version === 1`), atualização segura de vistas após crescimento de memória, progresso por blocos, cancelamento sem repetição e fallback estruturado para Python (Fase 13, Etapa 4).

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | `web/worker/optimal_wasm_runtime.ts` implementa `OptimalWasmRuntime` com carga sob demanda por URL relativa ou bytes, negociação de versão ABI (`OPTIMAL_WASM_ABI_VERSION = 1`) e relatório `OptimalEngineReport` (`engine_requested`, `engine_effective`, `abi_version`, `wasm_available`, `fallback_reason`). |
| 2. | Todas as alocações (`cl_alloc_f64`/`cl_alloc_i32`) são liberadas deterministicamente em `finally`, e as vistas `Float64Array`/`Int32Array` são reobtidas de `memory.buffer` após cada alocação e cada chamada para segurança frente a `memory.grow`. |
| 3. | Execução em blocos interrompíveis (`chunkRows`), progresso (`onProgress`) e cancelamento via `signal.aborted` encerram imediatamente sem disparar repetição. |
| 4. | `tests/unit/f7/optimal_wasm_runtime.test.ts` executa o binário real `optimal_control_rust.wasm` via `WebAssembly.instantiate`, validando ABI, paridade VJP em `f64`, progresso por bloco, cancelamento, falha HTTP 404 (`load_failed_http_404`) e ABI incompatível (`incompatible_abi`). |
| 5. | Alterações restritas a `web/worker/optimal_wasm_runtime.ts`, `tests/unit/f7/optimal_wasm_runtime.test.ts`, `docs/audits/handoffs/WP-V2-P13-08-F7-WORKER.md` e `PROJECT_STATE.json`. |
| 6. | Executados `npm --prefix web run typecheck` e `npm --prefix web run test:unit:f7` (19 arquivos de teste, 128/128 passando, 0 falhas). |
| 7. | RPCs existentes, limites, persistência e isolamento por tarefa 100% preservados; Python permanece como padrão até ativação por perfil. |
| 8. | Comando oficial `npm --prefix web run typecheck && npm --prefix web run test:unit:f7`: PASS (128/128). |
| 9. | Exibição de motor efetivo e motivo de recuperação na interface pertence ao próximo pacote `WP-V2-P13-09-F8-UI`. |
| 10. | Cancelamento e entrada inválida nunca disparam repetição silenciosa. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: `764c6f568552e2a374884369304991c7e1e0ea26`.
- Data (UTC): 2026-12-20.
- Veredito F9: `accepted`.
