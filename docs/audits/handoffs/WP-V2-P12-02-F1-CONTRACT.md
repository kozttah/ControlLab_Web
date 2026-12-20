# WP-V2-P12-02-F1-CONTRACT · Parecer F9

Aceite do contrato de configuração, artefatos, RPCs e identidades por etapa (`phase="critic"` e `phase="actor"`) no método `harmonic_vi`, preservando compatibilidade com projetos antigos e arquivos `.ctrlab`.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | `control_lab/core/rpc_meshless.py` e `control_lab/io/meshless.py` separam `phase="critic"` (só crítico, sem política/diagnóstico) e `phase="actor"` (refinamento do ator com crítico congelado validado por `validate_refit_critic`). |
| 2. | `prepare` e `train` rejeitam com `VALIDATION_ERROR` combinações inválidas (`phase="actor"` sem `weights`, `phase="critic"` com `weights`, `phase` fora de `harmonic_vi`, snapshots obsoletos ou adulterados). |
| 3. | `budget(problem, refit=..., critic_only=...)` distingue orçamento conservador de cada etapa (`actor_epochs == 0` e `trace_points == 0` para crítico; `critic_epochs == 0` e `refit == True` para ator) mantendo os tetos vigentes. |
| 4. | `tests/unit/f1/test_actor_loss_rpc.py` ampliado com `test_phase12_stage_prepare_rejections_and_ctrlab_roundtrip`, cobrindo preparação por etapa, recusas fail-closed, roundtrip `.ctrlab` completo e arquivo legado sem inventar pesos. |
| 5. | Alterações restritas a `tests/unit/f1/test_actor_loss_rpc.py` e `docs/audits/handoffs/WP-V2-P12-02-F1-CONTRACT.md`, dentro de `allowed_paths`, sem tocar `contracts/fixtures/` nem relaxar oráculos. |
| 6. | Verificação em CPython 3.12; validação de etapas F6, Worker F7, UI F8 e navegadores reais segue nos WPs P12-03..P12-06. |
| 7. | Compatibilidade retroativa confirmada: `.ctrlab` de ensaio completo preserva `critic_weights_hash`, `weights_hash` e `diagnostic.status`; arquivo legado reabre com `snapshot=None` e `diagnostic.status="pending"`. |
| 8. | Comando oficial `python3 -m pytest -q tests/unit/f1/test_actor_loss_contract.py tests/unit/f1/test_actor_loss_rpc.py tests/unit/f1/test_meshless_contract.py`: 57/57 passed (1.45s). |
| 9. | O aceite de contrato F1 não certifica cancelamento real no Worker Pyodide nem exibição dos atalhos na UI. |
| 10. | Persistência `.ctrlab` permanece restrita ao ensaio completo conforme Seção 13.1; crítico isolado permanece em sessão até o refinamento do ator. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: `81f074606d0893bb0a1f7d41f2f5985b224ab474`.
- Data (UTC): 2026-12-20.
- Veredito F9: `accepted`.
