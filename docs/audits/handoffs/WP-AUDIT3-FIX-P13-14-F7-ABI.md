# WP-AUDIT3-FIX-P13-14-F7-ABI · Parecer F9

Aceite da exposição completa das 5 exportações WASM (`tape`, `vi`, `actor`, `howard`, `transport`) em `web/worker/optimal_wasm_runtime.ts`, da correção de invalidação de estado na recarga (achado `P13-2`) e do controle de cancelamento/supressão de resultados tardios.

## Reprodução e correção do contraexemplo P13-2

- Antes da correção: `load({ wasmBytes })` seguido de `load({ wasmUrl, fetchImpl: () => 404 })` na mesma instância mantinha `this.exports` ativo e reportava `engine_effective: "rust_wasm"` e `fallback_reason: null`.
- Após a correção: `invalidateLoadedState()` limpa imediatamente `exports`, `abiVersion` e `capabilities` em qualquer falha de HTTP, ausência de fonte, ausência de exportações, incompatibilidade de ABI ou exceção de instanciação, reportando `wasm_available: false`, `engine_effective: "python"` e `fallback_reason: "load_failed_http_404"`.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | `web/worker/optimal_wasm_runtime.ts` expõe `evalTapeVjp`, `evalViRk4Batch`, `evalActorRk4Vjp`, `solveHoward` (com `initialValues` e `history`) e `buildUniformTransport`, além de verificação por capacidade (`capabilities`, `supported_stages`) e contadores observados por operação (`getOperationCounts`). |
| 2. | `WasmArena` re-adquire vistas `Float64Array`/`Int32Array` diretamente sobre `memory.buffer` em cada escrita/leitura (seguro sob crescimento da memória linear) e libera todos os ponteiros em `finally` na ordem reversa. |
| 3. | `load()` invalida o estado anterior em HTTP 404, versão ABI incompatível e exportações ausentes, além de proteger contra corridas assíncronas via `loadGeneration`. |
| 4. | `beginTask`/`cancelTask`/`signal` suprimem resultados tardios e interrompem imediatamente em lote sem retentativa. |
| 5. | Alterações restritas a `web/worker/optimal_wasm_runtime.ts`, `tests/unit/f7/optimal_rust_abi.test.ts`, `docs/audits/handoffs/WP-AUDIT3-FIX-P13-14-F7-ABI.md` e `PROJECT_STATE.json`. |
| 6. | Executados `npm --prefix web run typecheck`, `node --test tests/unit/f7/optimal_rust_abi.test.ts` (3/3) e `npm --prefix web run test:unit:f7` (131/131, 20 arquivos). |
| 7. | Compatibilidade retroativa com F8 preservada mantendo novos campos opcionais em `OptimalEngineReport`. |
| 8. | Todos os comandos oficiais de `WP-AUDIT3-FIX-P13-14-F7-ABI` aprovados com saída 0. |
| 9. | Integração dos kernels Rust no pipeline de treino sem malha pertence ao próximo pacote `WP-AUDIT3-FIX-P13-15-F6-TRAIN`. |
| 10. | Nenhuma dependência externa adicionada ao `package.json`. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: `5bd374070ca92b19597465127535d525a94d47f2`.
- Data (UTC): 2026-12-20.
- Veredito F9: `accepted`.
