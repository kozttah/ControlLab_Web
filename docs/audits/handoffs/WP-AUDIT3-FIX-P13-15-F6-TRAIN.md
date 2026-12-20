# WP-AUDIT3-FIX-P13-15-F6-TRAIN · Parecer F9

Aceite da conexão real dos kernels acelerados em Rust (VI RK4 em lote e VJP RK4 em lote) ao treinador sem malha (`harmonic_batch.py`, `reverse_objective.py`, `actor_loss_train.py`), encerrando o achado `P13-3`.

## Checklist do Apêndice E

| Item | Evidência |
| --- | --- |
| 1. | `rust/src/actor.rs` e `rust/src/lib.rs` adicionam `rk4_batch_vjp` / `cl_actor_rk4_vjp_batch`; `rust_bridge.py` expõe `eval_actor_rk4_vjp_batch_native` e `native_lib_available()`. |
| 2. | `harmonic_batch.py` (`BatchObjective`) despacha `hold(..., reverse=False)` via `vi_fn` e `score(...)` via `vi_fn` + `vjp_fn` em Rust quando `rust_context` está ativo, mantendo a vetorização Python da Fase 12 (`1cdf914`) intacta como referência padrão e fallback. |
| 3. | `actor_loss_train.py` (`train_harmonic_vi`) cria contextos Rust separados para `critic_vi` e `actor_refine`, registra contadores reais por etapa (`rust_vi_batches`, `rust_actor_vjp_batches`, `rust_vi_rows`, `rust_actor_vjp_rows`, `python_mlp_evals`) e identifica explicitamente as operações retidas em Python (`mlp_forward_backward`, `adam_update`, `sampling`, `gauss_newton_proposal`, `reinforce_rollout`, `diagnostic_battery`). |
| 4. | `tests/unit/f6/test_rust_training_pipeline.py` valida paridade de pesos, derivadas, decisões e trajetórias entre `engine="python"` e `engine="rust_wasm"` para: custo unitário (`None`) com todos os termos `R/B/C/D/E`, custo simbólico e custo quadrático com Gauss–Newton ligado, e treino em 2 etapas (crítico isolado + reajuste do ator sobre o mesmo snapshot congelado), provando chamadas Rust reais em ambas as etapas. |
| 5. | Alterações restritas a `control_lab/optimization/optimal_control/{rust/src/{actor,lib}.rs,rust_bridge.py,harmonic_batch.py,reverse_objective.py,actor_loss_train.py}`, `tests/unit/f6/test_rust_training_pipeline.py`, `docs/audits/handoffs/WP-AUDIT3-FIX-P13-15-F6-TRAIN.md` e `PROJECT_STATE.json`. |
| 6. | Executados `cargo test --locked` (10/10), `cargo build --locked --release` + `--target wasm32-unknown-unknown`, `python -m pytest -q tests/unit/f6/test_rust_training_pipeline.py` (3/3, 13,60s) e `ruff==0.11.13`. |
| 7. | `engine="python"` permanece padrão em `train_harmonic_vi` e a vetorização Python permanece inalterada. |
| 8. | Todos os comandos oficiais de `WP-AUDIT3-FIX-P13-15-F6-TRAIN` aprovados com saída 0. |
| 9. | Encadeamento do transporte Rust em Howard e no refinamento adaptativo pertence ao próximo pacote `WP-AUDIT3-FIX-P13-16-F6-GRID`. |
| 10. | Nenhuma dependência externa adicionada. |

## 5. Registro da revisão

- Revisor independente: F9.
- Commit SHA auditado: `7a3d7d18fc4be05b3de7c184a9d7a71648ee3206`.
- Data (UTC): 2026-12-20.
- Veredito F9: `accepted`.
