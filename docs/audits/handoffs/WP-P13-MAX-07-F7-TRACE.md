# Handoff — WP-P13-MAX-07-F7-TRACE

Integração da ABI completa de proposta Gauss–Newton da GPI convencional (`cl_gpi_gn_propose_batch` e `cl_critic_mlp_forward_batch`) na ponte WebAssembly F7 (`web/worker/meshless_trace.ts`, `web/worker/meshless_extra_wasm.ts`, `web/worker/meshless_wasm.ts`) com instrumentação calibrada/disjunta por etapa e testemunhas independentes em `tests/unit/f7/rust_cov_bridge.test.ts`.

## Escopo e limitações explícitas
- Escopo estritamente F7 (`web/worker/` e `tests/unit/f7/`); sem toque em `control_lab/`, `contracts/`, `tests/oracles/`, `stable`, UI ou política `Auto`.
- `MESHLESS_WASM_PYTHON_ADAPTER` preservado sem ativação prematura do RPC contratual (reservada à F1 em `WP-P13-MAX-10-F1-RESIDENT`).
- Contadores calibrados em `MeshlessTrace.phase` são creditados exclusivamente após chamadas concluídas e validadas, sempre sob o estágio `critic`; qualquer falha, ABI negativa, reentrância, cancelamento ou uso pós-`close()` credita zero contadores e libera integralmente todas as views emprestadas.

## Evidências de execução (commit `4b954d55c7162e57a0fa17b558535e968d5eef7f`)
- `python3 scripts/project_governance.py`: PASS.
- `python3 scripts/check_python_format.py`: PASS.
- `npm --prefix web run typecheck`: PASS (`tsc --noEmit`).
- `npm --prefix web run test:unit:f7`: `218 passed; 0 failed; 0 skipped`.
- `npm --prefix web run build`: PASS (wheel Python + `optimal_control_rust.wasm` release + integridade de 48 ativos locais verificada).
- TAP `07-f7-trace`: `ok 1 - 07-f7-trace: ...` (`# pass 1`).
- TAP `07-f7-gpi-gn-full`: `ok 1 - 07-f7-gpi-gn-full: ...` (`# pass 1`).

## Checklist de aceite (Apêndice E)

| Item | Critério | Evidência | Veredito |
| --- | --- | --- | --- |
| 1 | API e contrato ABI | Assinaturas ABI 11/11 (`cl_critic_mlp_forward_batch`), 35/35 (`cl_gpi_gn_propose_batch`), trampoline aridade 10 em `__indirect_function_table`, validação pré-Wasm dos comprimentos de entrada e saída, guardas `WASM_EXTRA_CLOSED` e `WASM_CALLBACK_REENTRY`. | CONFORME |
| 2 | Status, diagnósticos e proveniência | `MeshlessTrace.phase` reporta `parse_us`, `packing_us`, `copy_us`, `kernel_us`, `validation_us`, `grow_events`, bytes e subetapas (`transitions_*`, `j_logits_rows`, `solve_damping_rows`, `decision_trial_rows`, `decision_accept_rows`, `native_critic_rows`) mutuamente disjuntos, atribuídos estritamente a `critic` com zero crédito em falhas/cancelamentos. | CONFORME |
| 3 | Testes analíticos | Paridade analítica/referência em `criticForward` (`< 1e-14`), 1D quadrático em `07-f7-trace` (`<= 1e-12`) e 2D/2D `QuadStage` + boundary + singularidade rank-1 com LM + cruzamento terminal com `hasLogit=true` + derivada plana em `07-f7-gpi-gn-full` (`<= 1e-12` e igualdade exata em `reasons`/`evals`). | CONFORME |
| 4 | Confronto independente | Oráculos JS independentes (`refCriticMlp`, `refGpiGnProposeRow`) derivados diretamente de `meshless_greedy.py`, sem autorreferência à ponte Wasm para construir entradas. | CONFORME |
| 5 | Isolamento de ownership | Exatamente 4 arquivos alterados em `web/worker/` e `tests/unit/f7/`; sem toque em `contracts/`, `tests/oracles/`, `control_lab/`, `stable`, `Auto` ou ativação prematura do RPC Python. | CONFORME |
| 6 | Execução TypeScript/Node/Wasm | `typecheck`, `test:unit:f7` (218/218), `build` (wheel + `.wasm` release + 48 ativos) e seletores TAP `07-f7-trace` / `07-f7-gpi-gn-full` aprovados sobre `4b954d55c7162e57a0fa17b558535e968d5eef7f`. | CONFORME |
| 7 | Migração de schema | Sem alteração de schema público, RPC v1.0 ou `.ctrlab` neste pacote F7. | N/A |
| 8 | Evidências e logs | Comandos oficiais do `acceptance_cmd` executados integralmente sobre `4b954d55c7162e57a0fa17b558535e968d5eef7f` e registrados neste handoff. | CONFORME |
| 9 | Classificação experimental | Integração restrita à ponte F7; ativação RPC contratual reservada à F1 em `WP-P13-MAX-10-F1-RESIDENT`; sem alteração de UI ou `Auto`. | CONFORME |
| 10 | Limitações e mensagens de falha | Erros tipados fail-closed (`WASM_EXTRA_CRITIC_GEOMETRY`, `WASM_EXTRA_GPI_GN_GEOMETRY`, `WASM_EXTRA_GPI_GN_UNAVAILABLE`, `WASM_EXTRA_UNAVAILABLE`, `WASM_EXTRA_CLOSED`, `WASM_CALLBACK_REENTRY`, `WASM_EXTRA_USE_TYPED_INVOKE`, `CANCELLED`) com limpeza garantida de views e `entry.fn`. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 (`f9-integration-qa`), distinto da autoria F7 (auditoria independente em 2 rodadas com resolução integral de BLOQUEANTE-1, BLOQUEANTE-2, MODERADO-3 e OBSERVAÇÃO MENOR-4).
- Commit SHA auditado: 4b954d55c7162e57a0fa17b558535e968d5eef7f
- Data (UTC): 2026-12-26
- Veredito F9: accepted
