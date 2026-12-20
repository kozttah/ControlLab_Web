# WP-AUDIT3-FIX-P13-18-F8-UI · Parecer F9

Aceite da exposição do seletor de motor (`Python`, `Rust/WASM`, `Automático`) e do diagnóstico por etapa na bancada de controle ótimo (`web/features/optimal_control/engine_status.ts` e `web/features/optimal_control/view.ts`), encerrando o achado `P13-5`.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | `web/features/optimal_control/engine_status.ts` implementa `buildEngineSelectorOptions`, `resolveConservativeEngine`, `formatExecutionProvenance`, `restoreEngineSelection` e `serializeEngineSelection`, mantendo `Automático` conservador em Python até qualificação independente do perfil (`profileQualifiedForAuto: false`). |
| 2. | `web/features/optimal_control/view.ts` renderiza `<select id="optimal-engine-select" aria-label="Motor de cálculo de controle ótimo">` e `<div id="optimal-engine-diagnostic" role="status" aria-live="polite">` com suporte a teclado, classe `touch-control` para telas móveis, persistência em `setRecord`/`saveRecord`, encaminhamento condicional de `engine` nos RPCs e exibição de etapas híbridas, recuperação em Python e resultado `critic_only` sem ator. |
| 3. | `tests/unit/f8/optimal_rust_selection.test.ts` valida opções conforme capacidades, modo `Automático` conservador, indisponibilidade de WASM, persistência com padrão `python` para legados, etapas híbridas, resultado sem ator (`hasActorStage === false`) e diagnóstico exportado em recuperação de Picard. |
| 4. | Alterações restritas a `web/features/optimal_control/{engine_status,view}.ts`, `tests/unit/f8/optimal_rust_selection.test.ts`, `docs/audits/handoffs/WP-AUDIT3-FIX-P13-18-F8-UI.md` e `PROJECT_STATE.json`. |
| 5. | Executados `npm --prefix web run typecheck`, `node --test tests/unit/f8/optimal_rust_selection.test.ts` (2/2) e `npm --prefix web test` (suíte completa Web, saída 0). |
| 6. | Compatibilidade retroativa com `tests/unit/f8/optimal_engine_status.test.ts` preservada integralmente. |
| 7. | `Python` permanece como padrão inicial do seletor e `Automático` permanece conservador. |
| 8. | Todos os comandos oficiais de `WP-AUDIT3-FIX-P13-18-F8-UI` aprovados com saída 0. |
| 9. | Benchmark de ponta a ponta e prova de falha em modo forçado sem `.wasm` pertencem ao próximo pacote `WP-AUDIT3-FIX-P13-19-F9-BENCH`. |
| 10. | Nenhuma dependência externa adicionada. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: `70f5b06c40bfa6e8fe7f164d01dc011b9454e139`.
- Data (UTC): 2026-12-20.
- Veredito F9: `accepted`.
