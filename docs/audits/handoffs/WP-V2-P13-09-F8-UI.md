# WP-V2-P13-09-F8-UI · Parecer F9

Aceite da camada de apresentação do motor efetivo, andamento por etapa e motivos de recuperação em Python (`web/features/optimal_control/engine_status.ts`) sem expor termos internos na jornada padrão e preservando as jornadas da bancada (Fase 13, Etapa 4).

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | `web/features/optimal_control/engine_status.ts` formata `Motor efetivo: Python (referência)` vs `Motor efetivo: acelerado (WASM)`, progresso por etapa (`critic`/`actor`/`grid`) e mensagens amigáveis em português para falhas de carga, ABI incompatível e fallback em dinâmica rígida. |
| 2. | Nenhuma exposição de códigos internos (`incompatible_abi`, `load_failed_http_404`, `stiff_picard_fallback`) no texto padrão ao usuário, preservando o diagnóstico estruturado exportável (`exportedDiagnostic`). |
| 3. | Zero novos DOM sinks (`lint:dom-sinks` mantém exatamente 205 sítios legados); seleção científica, duas etapas e layouts 390/1180 px preservados integralmente. |
| 4. | `tests/unit/f8/optimal_engine_status.test.ts` valida Python padrão, WASM ativo, fallback com tradução legível e formatação de progresso por etapa. |
| 5. | Alterações restritas a `web/features/optimal_control/engine_status.ts`, `tests/unit/f8/optimal_engine_status.test.ts`, `docs/audits/handoffs/WP-V2-P13-09-F8-UI.md` e `PROJECT_STATE.json`. |
| 6. | Executados `npm --prefix web run build`, `npm --prefix web run typecheck`, `npm --prefix web test` (60 arquivos de teste, 0 falhas) e `pytest -q tests/e2e/test_actor_loss_close.py` (3/3 em 30,36s). |
| 7. | Compatibilidade retroativa de jornadas, seletores e projetos legados preservada integralmente. |
| 8. | Comando oficial `npm --prefix web run typecheck && npm --prefix web test && python3 -m pytest -q tests/e2e/test_actor_loss_close.py`: PASS. |
| 9. | A auditoria de paridade, desempenho e ativação por perfil pertence à Etapa 5 (`WP-V2-P13-10-F9-PARITY` e `WP-V2-P13-11-F9-CLOSE`). |
| 10. | Python permanece como motor padrão até decisão explícita da F9 por perfil na Etapa 5. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: `6e74fe53d18a1cfbdd5748695399262bf4f45775`.
- Data (UTC): 2026-12-20.
- Veredito F9: `accepted`.
