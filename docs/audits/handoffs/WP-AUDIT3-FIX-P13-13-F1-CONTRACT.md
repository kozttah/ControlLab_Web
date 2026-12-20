# WP-AUDIT3-FIX-P13-13-F1-CONTRACT · Parecer F9

Aceite da definição de seleção de motor (`python`, `rust_wasm`, `auto`) e proveniência estruturada por etapa no contrato RPC e na persistência `.ctrlab`, endereçando a base contratual do achado `P13-5`.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | `control_lab/core/optimal_rust_contract.py` define `validate_engine_selection` (padrão `python` para projetos legados), `build_stage_execution_provenance`, `build_execution_provenance` e `validate_execution_provenance`, registrando motor solicitado/efetivo, capacidade, versões (`CONTRACT_VERSION`, `ENGINE_ABI_VERSION`), `task_id`, contadores por operação e `fallback_reason`. |
| 2. | Separação estrita entre disponibilidade (`wasm_available`) e execução comprovada (`executed_in_rust`, exigindo contagem observada > 0). Caminhos mistos (Rust + Python na mesma etapa ou entre etapas) são classificados como `mixed_path=True` e `engine_effective="hybrid"`. Tentativas de forjar `rust_wasm` sem contagem Rust são rejeitadas por `validate_execution_provenance`. |
| 3. | `rpc_optimal_control.py` e `rpc_meshless.py` aceitam `engine` opcional no payload RPC (padrão `python`), emitem `engine_capabilities` no `prepare` e `engine_provenance` por etapa em `solve`, `train`, `critic_only` e `diagnose`. |
| 4. | `io/optimal_control.py` e `io/meshless.py` suportam `engine_selection` e `engine_provenance` opcionais em `.ctrlab` (`config_only` preserva `engine_selection` e descarta `engine_provenance`), mantendo compatibilidade integral com projetos legados e independência de motor na identidade do crítico (`critic_config_hash`, `critic_weights_hash`, `validate_refit_critic`). |
| 5. | Alterações restritas a `control_lab/core/{optimal_rust_contract,rpc_optimal_control,rpc_meshless}.py`, `control_lab/io/{optimal_control,meshless}.py`, `tests/unit/f1/test_rust_execution_contract.py`, `docs/audits/handoffs/WP-AUDIT3-FIX-P13-13-F1-CONTRACT.md` e `PROJECT_STATE.json`. Extensão de schema em `contracts/schemas/` submetida à F9 para aprovação no fechamento (`WP-AUDIT3-FIX-P13-20-F9-CLOSE`). |
| 6. | Executados `python -m pytest -q tests/unit/f1/test_rust_execution_contract.py tests/unit/f1/test_optimal_rust_contract.py tests/unit/f1/test_optimal_control_contract.py tests/unit/f1/test_meshless_rpc.py tests/unit/f1/test_actor_loss_rpc.py` (69/69) e `ruff==0.11.13`. |
| 7. | Projetos legados sem campo `engine` ou `engine_selection` mantêm `python` como padrão sem quebra de compatibilidade. |
| 8. | Comando oficial de `WP-AUDIT3-FIX-P13-13-F1-CONTRACT` aprovado com saída 0. |
| 9. | Ligação das exportações WASM no Worker e correção de recarga pertencem ao próximo pacote `WP-AUDIT3-FIX-P13-14-F7-ABI`. |
| 10. | Nenhuma dependência externa adicionada. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: `22dfcfd4fda570bfe1da7fca547e4652981d334c`.
- Data (UTC): 2026-12-20.
- Veredito F9: `accepted`.
