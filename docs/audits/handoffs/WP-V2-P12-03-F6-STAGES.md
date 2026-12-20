# WP-V2-P12-03-F6-STAGES · Parecer F9

Aceite das etapas separadas do motor `harmonic_vi` (`critic_only=True` e `critic_weights=...`), comparação pareada contra o caminho combinado e semântica de cancelamento em ambas as etapas.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | `control_lab/optimization/optimal_control/actor_loss_train.py` executa a VI harmônica isolada quando `critic_only=True` (sem instanciar ator, sem rodar bateria e sem emitir diagnóstico fictício) e ajusta apenas o ator com crítico congelado quando `critic_weights` é fornecido. |
| 2. | `critic_only=True` propaga `CancelledError` sem retornar snapshot parcial de crítico; o cancelamento na etapa do ator retorna `status="cancelled"` e `diagnostic.status="incomplete"` com `executed=0`. |
| 3. | Comparação pareada com semente e orçamento idênticos comprova igualdade exata de `critic`, `vi_history`, `actor` e `diagnostic.runs` entre o fluxo em duas etapas e o fluxo combinado. |
| 4. | `tests/unit/f6/test_actor_loss_train.py` ampliado com `test_harmonic_vi_critic_only_and_frozen_actor_stage_match_combined`, validando isolamento só-crítico, `stop_reason="reused_critic"`, igualdade pareada e cancelamento nas duas etapas. |
| 5. | Alterações restritas a `tests/unit/f6/test_actor_loss_train.py` e `docs/audits/handoffs/WP-V2-P12-03-F6-STAGES.md`, dentro de `allowed_paths`, sem alterar oráculos ou fórmulas científicas. |
| 6. | Executado em CPython 3.12; validação de Worker F7, UI F8 e navegadores reais (Pyodide) segue nos pacotes P12-04..P12-06. |
| 7. | Nenhuma alteração de contrato, formato `.ctrlab` ou compatibilidade retroativa. |
| 8. | Comando oficial `python3 -m pytest -q tests/unit/f6/test_actor_loss_train.py tests/unit/f6/test_actor_loss_vi.py tests/unit/f1/test_actor_loss_rpc.py::test_explicit_critic_then_actor_without_dummy_fit`: 9/9 passed (1.59s). |
| 9. | Aceite de F6 não certifica roteamento do Worker, persistência de sessão web ou interface de atalhos A–F. |
| 10. | Recálculo do professor na etapa do ator ocorre exclusivamente sobre o crítico congelado (`stop_reason="reused_critic"`), sem repetir épocas de VI nem modificar os pesos do crítico. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: `ffb2a3f60c7c6fb8a07a0cb78c02c75abf5aacda`.
- Data (UTC): 2026-12-20.
- Veredito F9: `accepted`.
