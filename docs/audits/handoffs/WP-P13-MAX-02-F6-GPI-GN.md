# Handoff — WP-P13-MAX-02-F6-GPI-GN

Base atualizada 05311c667c6530a8749365913ca269b869257b47 (inclui GPI direta LQR, que permanece sem mudança). Costura interna opt-in rust_gpi_kernels["conventional_gn_batches"]=True, avaliada só com use_gauss_newton ligada. Caixa reutiliza vi_fn; elipse usa domain_vi_fn retido e terminal_fn qualificados. Sem ABI nova, Worker, promoção de Auto ou mudança de modo.

A primeira tranche agrupa no Rust a propagação RK4 das ações candidatas. Não é o kernel GN da VI. Uma continuação por origem mantém a mesma sequência, stencil 2e-5, coordenadas livres, residual quadrático ou unitário, logits brutos, Jacobiano, damping, teste de escala, solver das equações normais, trust radius, contato e comparação de Q. Jacobiano, logits, solver e aceitação permanecem Python. O agrupador não antecipa as tentativas de um estado: em cada rodada, uma requisição da linha viva, então o resultado entra na busca original. Linhas independentes podem intercalar, sem mudar a ordem dentro de cada linha. Elipse, custo e fallback rasante continuam sob o adaptador qualificado. Cancelamento fecha as continuações; a guarda Adam opt-in evita escrita após VJP cancelada.

Cap: 128 origens e tamanho de minibatch; preflight reserva scratch de Jacobianos e objetos suspensos. Limites lógicos de avaliação não mudam. gn_stencil_requests e gn_trial_requests são chamadas lógicas; gn_batched_rk4_batches e gn_batched_rk4_rows são subconjuntos já incluídos nos totais rust_rk4_* e não devem ser somados. gn_accepted_rows conta a aceitação pelo professor. GN off não emite subtotais nem reserva scratch novo.

Oráculos: fórmula de GN e stencil unilateral independentes; 6×2 unitário, 12×4 simbólico e 20×4 quadrático comparados com Rust anterior + GN escalar, mesmos resultados; LQR zero/quadrático, GN off, cancelamento em RK4 ou MLP VJP. Verificação adicional carrega o meshless_greedy.py original de 512fa27 em módulo distinto e confere todos os campos e comandos bit a bit: 300 casos, seed 41, caixas assimétricas, coordenadas fixas, contato, inválidos e logit adversarial. Oráculos normativos não alterados.

Gates: Rust nativo (ABI existente), Ruff 0.11.13, mypy e pytest convencional/direta/VI/LQR. F9 deve auditar a ciência isolada após fechar a base formal. Speedup no Worker deve ser demonstrado no MAX-03, sem retirar diagnóstico nem mudar problema, GN ou sementes para ganhar a meta.

R2 rebase onto 104c6664ad5b8bbba60b818f1ae9f8ae731ae915. Literal gate: pytest tests/unit/f6/test_rust_cov_gpi.py -k rust_max_gpi_gn. To reproduce historical parity: python -m tests.unit.f6.gn_history_oracle. Neutral gn_scalar_recheck_rows is a delta of python_rk4_classification_rows during GN only (already included in that total); it identifies fallback integration and is distinct from logical requests, native batches and accepted proposals. Adversarial cost and ULP endpoint tests compare full decisions and traces to scalar reference. Freeze made during baseline timing window; R2 numerical execution awaits F9 clearance.


## Checklist de aceite

| Item | Evidência |
| --- | --- |
| 1 | Patch oficial SHA-256 `9c8d2514c64ebc51b3331afb3e70fc6e6cd38a2106e8a99e47347060413803bb` reaplicado pela F9 sobre `c0b8b5e`. |
| 2 | Árvore exata `28ac75e47836f9050cc384a637eb58978e166e14` e os seis blobs tocados são idênticos aos da R2 testada. |
| 3 | Dez testes Cargo e build nativo passaram no ambiente independente. |
| 4 | 20 regressões e 9 testes selecionados pelo comando oficial passaram; autora F6 rodou 59 regressões. |
| 5 | 300 históricos reproduziram todos os campos e comandos bit a bit. |
| 6 | Casos unitários, simbólicos, quadráticos, alvo caixa e por ponto, margem ULP e custo parcial em paridade. |
| 7 | Um pedido por origem em cada rodada; ordem e decisões escalares mantidas. Memória de scratch reservada e sem ampliar limite. |
| 8 | Contagens GN em lote e reavaliações escalares são subtotais; não dão crédito duplicado. GN desligado não reporta lotes GN. |
| 9 | Cancelamento após RK4 ou VJP da MLP e gradiente inválido não comitam mutações indevidas do ator. |
| 10 | Jacobiano, logits, amortecimento, solve, confiança e aceite permanecem host. Sem GN integral, Worker, Auto ou ganho medido neste aceite. |

## 5. Revisão independente

- Revisor independente: F9, distinto da autoria F6.
- Commit SHA auditado: 10a3fb9fb3d2899b82a5ab64a4f8c223d0d4653a
- Data (UTC): 2026-12-21.
- Veredito F9: accepted, escopo exclusivamente F6 nativo, equivalente ao commit local `aacd48bf3a9e0ad9d4232d32b3dbed8b29f4adde`.
