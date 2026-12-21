# WP-P13-COV-10-F6-LOSS — F6 → F9

1. **Base e contrato.** Main `2b4041edcdc25af59b237ed547899d461f1e3fa1`. Costura privada `rust_kernels["score_rollout_batches"] = True` usada só em E; não é campo RPC, não se anuncia no Worker e não habilita Auto. Requer `vi_fn`, `network_forward`, `network_vjp` já existentes no backend Rust. Método e alvos não mudam.
2. **Inventário.** R: MLP forward/VJP em lotes e MSE host; B: RK4/adjunto/MLP em lotes, hinge host; C: visita RK4 e avaliação/VJP em lotes; D: RK4 retido, VJP, adjunto ator/modelo, MLP em lotes, agregação temporal host. Esses quatro caminhos mantêm implementação e saídas. E previamente fazia RK4 Python escalar e MLP forward/VJP por amostra; agora agrupa só linhas vivas na mesma profundidade temporal e aplica VJP aos comandos com derivada destacada.
3. **Invariantes de E.** Cada origem conserva sua seed filha gerada de `SeedSequence(seed, spawn_key=(0x4553434F,*stream))` em ordem das origens; o stream é o mesmo (estágio, época, minibatch) e uma origem terminada não consome o RNG de outra. Ruído recobrado de `(z-mu)/sigma`, clipping e escala físicos iguais. Adjoint raw sem derivadas pelo estado, ruído, u, baseline e retorno; erro/custo não inventados. Preserva soma de escores temporais por trajetória e média pelo número total de origens (inclusive absorventes). Ordem de redução da gradient pode causar arredondamento, não há promessa bitwise.
4. **Ramos.** Chegada inicial não gera passo nem amostra; chegada ao fim da retenção contabiliza custo antes de encerrar; falha retorna 1; truncamento usa crítico congelado. Reutiliza máscara/custo trapezoidal/guarda de borda de COV08; rejeição ou fronteira sensível verifica transição Python. Crítico, RNG, custo não unitário, retorno/baseline, Adam, diagnóstico e controle de fluxo seguem Python. Elipse permanece referência.
5. **Recursos.** No máximo 128 origens por lote mais teto de 2 MiB de dados numéricos da fita E (índice, estado físico, ruído, logp, baseline); ativações só no depth atual, recomputadas com ator imutável no VJP. Orçamento de avaliação é n×H antes de qualquer transição, cancelamento é distinguido de falha. Capacidade só é inicializada quando o peso E >0 e etapa ativa.
6. **Proveniência.** `rust_score_rk4_batches` e `rust_score_rk4_rows` indicam a etapa E que realmente passou no kernel; `python_score_rk4_classification_rows` e `python_score_cost_rows` quando aplicáveis. Os contadores gerais de MLP continuam compartilhados; não somar contadores de linhas e batches de estágios diferentes como prova de trabalho total.
7. **Oráculos.** Ações de duas escalas assimétricas materializadas com streams filhos independentes; validação analítica do retorno/baseline e FD de verossimilhança com ações latentes e vantagens destacadas; casos mistos de origem absorvente, chegada, saída e truncamento, mais execução atravessando 128 origens sem mudar stream, cancelamento dentro da transição e da última VJP (sem Adam ou alteração de pesos) e orçamento. Mesmos pesos/critic refit/histórico/diagnóstico e perdas R/B/C/D/E isoladas e combinadas quando só se alterna a nova capacidade.
8. **Gates.** Ruff 0.11.13 check e format --check, Cargo locked (10/10), builds release nativo+WASM, 32 testes Python incluindo gate, perdas legadas e regressão COV09, mypy follow-imports=skip. Sem alteração de oráculos normativos.
9. **Perfil exploratório CPython nativo, não navegador.** 80 pontos/6 estados, seed 0, H16, 1 época de refit, mesmo crítico, BLAS 1, cinco pares com ordem alternada, mesmo backend Rust para R/B/C/D e MLP. Medianas do refit antes→depois, ms: R 19,2→19,9; B 25,7→23,3; C 39,4→37,7; D 63,5→60,8 (controle de ruído de medição; nenhuma mudança nestes casos); E 274,3→64,2 (4,27×); R+B+C+D+E 376,0→135,1 (2,78×). Cronômetro só E: 255,9→44,2 ms isolado; 290,3→47,4 ms no combinado. Nos casos com E, 48 lotes/820 linhas RK4 Rust, 3 linhas classificadas também em Python. Diagnóstico fora do cronômetro interno de treino.
10. **Reprodução/parecer.** De `tests.unit.f6.test_rust_cov_loss`, construir `MeshlessProblem.from_dict(profile_dto(termos))` com horizonte alterado a 16, congelar `train_harmonic_vi(p, critic_only=True)["critic"]` e alternar cinco vezes os dois valores da chave com o mesmo `SCORE` e `critic_weights`. Medir `training_seconds` e, para E, instrumentar tempo apenas nas chamadas `actor_loss_train.reinforce_rollout` e `harmonic_score_batch.reinforce_rollout_batched`. F9 deve repetir gate e verificar os ramos, o desligamento e a trilha; este handoff não indica aceitação nem desempenho no browser.

## Checklist do Apêndice E

| Item | Evidência |
|---|---|
| 1 | Costura interna que mantém o gradiente de score destacado e não habilita o Worker. |
| 2 | Contadores de RK4/VJP Rust e custos host separados, sem crédito a rotas não executadas. |
| 3 | Oráculo de likelihood destacado, ruído fixado e seeds por origem, inclusive mais de um lote. |
| 4 | F9 reproduziu cancelamento na VJP terminal e ausência de ScoreResult/Adam. |
| 5 | Alterações restritas à F6, testes de sua propriedade e handoff. |
| 6 | Gate do candidato r2: Python 23/23 independente; 32/32 autor; Ruff 0.11.13; Cargo e builds validados. |
| 7 | R/B/C/D, pesos nulos, agenda, refit e crítico congelado preservados. |
| 8 | Contato, absorção, saída, truncamento e trajetória por sementes verificados. |
| 9 | CPython nativo exploratório: 4,27× E isolado e 2,78× combinado, abaixo da meta de 3×. |
| 10 | Sem promoção Worker/Auto, nem alegação de ganho no navegador. |

## 5. Revisão independente

- Revisor independente: F9, distinto da autoria F6.
- Commit SHA auditado: 467006888b6106b76f3a9f644ee99ba622566999, árvore 9eaecef38891344e4ee3e4e34fab5dbd24cd4d03 idêntica ao candidato 602e2b8f42396d979ca7145ad213e950e93616a8.
- Data (UTC): 2026-12-21.
- Veredito F9: accepted para REINFORCE híbrido em lotes e reparo de cancelamento, sem promoção em produção.
