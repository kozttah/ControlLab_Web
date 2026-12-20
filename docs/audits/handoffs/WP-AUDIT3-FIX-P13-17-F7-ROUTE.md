# WP-AUDIT3-FIX-P13-17-F7-ROUTE · Parecer F9

Aceite do roteamento dos dois métodos (malha e sem malha em duas etapas com retomada por snapshot) pelo Worker de produção via `OptimalRustDispatcher` (`web/worker/optimal_rust_dispatch.ts`), encerrando o achado `P13-2` no escopo de despacho.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | `web/worker/optimal_rust_dispatch.ts` implementa `OptimalRustDispatcher` (acoplado a `PyodideWorkerRuntime.optimalRust` em `web/worker/pyodide_worker.ts`) e `resolvePreviewWasmUrl` para caminhos relativos da prévia (`./wasm/optimal_control_rust.wasm`). |
| 2. | `runGridSolve` encadeia `buildUniformTransport` -> `solveHoward` em WASM com contagens observadas por etapa (`wasm_transport_tables`, `wasm_howard_solves`), progresso e recuperação explícita para Python em falha de Picard ou indisponibilidade. |
| 3. | `runMeshlessStage` executa `critic_vi` (`evalViRk4Batch`) e `actor_refine` (`evalActorRk4Vjp`) com retomada por `criticSnapshotHash`, contadores observados por etapa e classificação híbrida (`engine_effective: "hybrid"`, `mixed_path: true`). |
| 4. | Modo forçado (`forceWasm: true`) falha fechado (`WASM_FORCED_EXECUTION_FAILED`) se o binário WASM estiver ausente (HTTP 404) ou se nenhuma operação WASM for observada. Cancelamentos lançam `CANCELLED` sem nunca invocar fallback/retentativa. `restart()` reinicia o runtime limpo. |
| 5. | `web/bridge/protocol/optimal_control.ts` adiciona `OptimalEngineSelectionDto`, `OptimalEngineProvenanceDto` e `OptimalStageProvenanceDto` opcionais nos contratos wire. |
| 6. | Executados `npm --prefix web run typecheck`, `node --test tests/unit/f7/optimal_rust_dispatch.test.ts` (3/3) e `npm --prefix web run test:unit:f7` (134/134, 21 arquivos). |
| 7. | Projetos sem `engine` mantêm `"python"` como padrão. |
| 8. | Todos os comandos oficiais de `WP-AUDIT3-FIX-P13-17-F7-ROUTE` aprovados com saída 0. |
| 9. | Seletor na interface e diagnóstico por etapa pertencem ao próximo pacote `WP-AUDIT3-FIX-P13-18-F8-UI`. |
| 10. | Nenhuma dependência externa adicionada ao `package.json`. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: `d50642f7ab71c17f45fb0a66e2d69909382abb84`.
- Data (UTC): 2026-12-20.
- Veredito F9: `accepted`.
