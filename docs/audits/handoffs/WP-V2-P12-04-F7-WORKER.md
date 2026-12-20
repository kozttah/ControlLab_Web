# WP-V2-P12-04-F7-WORKER · Parecer F9

Aceite do roteamento, orçamento, validação pré-Python, persistência de snapshot do crítico e cancelamento por etapa (`phase="critic"` e `phase="actor"`) no Worker/Bridge da bancada de controle ótimo.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | `web/bridge/protocol/optimal_control.ts` e `web/worker/pyodide_worker.ts` roteiam `phase: "critic" | "actor"`, preservam `critic_snapshot` e validam campos obrigatórios antes de acionar o runtime Python. |
| 2. | Payloads inválidos (`phase` fora de `critic`/`actor`, `phase="actor"` sem `weights`, `phase="critic"` com `weights`, `critic_config_hash`/`critic_weights_hash` malformados) são recusados com `VALIDATION_ERROR` antes do despacho ao Worker. |
| 3. | Cancelamento real (`forceTerminate: true`) durante `phase="actor"` retorna `CANCELLED`, reinicia o Worker e permite retomar `phase="actor"` com o mesmo `critic_snapshot` sem repetir `phase="critic"`. |
| 4. | Cobertura em `tests/unit/f7/optimal_control_worker.test.ts` (`staged harmonic VI retries actor with the exact critic snapshot after cancellation` e testes de recusa de identidade/perda). |
| 5. | Nenhum arquivo fora de `allowed_paths` foi alterado; oráculos e tolerâncias preservados intactos. |
| 6. | Executado em Node.js com `tsc --noEmit` (51 arquivos TS) e suíte completa F7 (18 arquivos de teste, 126/126 passando); execução em Pyodide real nos navegadores segue no fechamento `WP-V2-P12-06-F9-CLOSE`. |
| 7. | Compatibilidade retroativa com projetos legados e fluxos combinados preservada sem regressão em nenhuma das 126 provas F7. |
| 8. | Comando oficial `npm --prefix web run typecheck && npm --prefix web run test:unit:f7`: PASS (126/126, 0 falhas, 0 skips). |
| 9. | Aceite de F7 não aprova exibição dos atalhos A–F nem jornadas DOM/mobile da UI (`WP-V2-P12-05-F8-UI`). |
| 10. | Progresso de `phase="critic"` emite apenas `meshless_train` sem diagnóstico fictício; `phase="actor"` preserva o isolamento de tarefa e não reaproveita resultados obsoletos após cancelamento. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: `5d835b313c5d493230cc0f93c4dd273a295f4e85`.
- Data (UTC): 2026-12-20.
- Veredito F9: `accepted`.
