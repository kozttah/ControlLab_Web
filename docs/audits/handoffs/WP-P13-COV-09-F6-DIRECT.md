# WP-P13-COV-09-F6-DIRECT — F6 → F9

1. **Base/escopo.** `386fe958f7409f884b82df2cc978a6b030257f8b`. Costura interna `train_meshless_gpi(..., rust_direct_gpi_kernels=...)`, somente GPI direta declarativa, alvo caixa. `rust_gpi_kernels` permanece convencional. Sem mudanças no DTO, Worker, ABI, solução exportada, Auto ou diagnóstico público.
2. **Contrato.** O mapa é uma retenção de duração dt, não horizonte novo: RK4 interno, trapézio nas pontas, composição harmônica, gradiente físico e conversão para saída tanh uma única vez. Valor/cotangente de contato tratados pela ramificação ativa, sem diferenciar predicados.
3. **Trabalho nativo.** Encaminha RK4 retido e VJP retido de estágios em lotes existentes, forward/VJP da MLP do ator, além dos lotes fixos da GPI convencional reutilizados para avaliação do crítico. Obrigatórios kernel RK4, VJP, forward/VJP do ator e capacidade retida. O ambiente de teste nativo fornece tudo via injeção, sem que o código científico importe ctypes.
4. **Trabalho Python.** Crítico e sua derivada, composição harmônica, Adam, supervisão dos lotes, cálculo do custo quadrático e parte da validação de custo simbólico. Uma origem absorvente, uma linha inválida e uma chegada rasante usam referência escalar. LQR elipsoidal continua no caminho escalar; a injeção explícita recusa. Verificação/rollout da política continuam independentes.
5. **Invariantes.** Mesma amostra/semente, ordem de minibatch, agenda B1/B5 com 2B épocas do ator, pesos frozen do crítico durante cada época do ator, zero gradiente para linhas inválidas, denominador igual ao tamanho de todo minibatch e sem Adam sem gradiente. Fora do domínio Q=1 e dx=du=0. Origem absorvente Q=0; contato no endpoint não elimina custo acumulado. Não há gn/warmup nesta GPI.
6. **Recursos.** Teto `min(128, batch_size, harmonic_batch_size, teto do retido)`; até 2 MiB para a fita retida original, com reserva conservadora explícita de quatro buffers desse porte e intermediários das linhas. OOM ou malformação não viram treino bem-sucedido. Cancelamento gera incompleto em treino e não dispara fallback. Contadores reais de forward, fita, VJP, MLP, referência escalar.
7. **Oráculos.** Diferenças centrais da função escalar original, longe de quinas: gradientes dx, du e dos parâmetros do ator; dois atuadores assimétricos com faixas e escalas diferentes; custos unitário, quadrático com termo cruzado e simbólico, 1/2/8 subpassos. Origem absorvente, contato pós-custo, saída do domínio e ação inválida comparados diretamente. Sem alterar fixtures normativas.
8. **Paridade fechada.** Ensaios B1/B5, 6 e 12 estados, ator e enumeração diagnóstica, mesmos pesos, histórico, métricas, trajetórias e contadores lógicos (exceção: relógios). Testes de orçamento, ausência de capacidade, modalidade errada, retorno malformado, OOM e cancelamento após a chamada VJP. Sem alegação de estabilidade/melhoria de política.
9. **Comando.** Rodar Cargo test/build nativo e release WASM com `--locked`, `pytest -q tests/unit/f6/{test_rust_cov_direct,test_rust_grid_pipeline,test_rust_training_pipeline,test_rust_cov_gpi,test_reverse_gpi_gpi,test_reverse_gpi_rk4,test_reverse_gpi_tape}.py`, Ruff e mypy. O gate oficial é a cadeia Cargo + release WASM + test_rust_grid_pipeline/test_rust_training_pipeline/test_rust_cov_direct.
10. **F9.** Revisar independentemente em árvore limpa: retenção/adjunto/contato/máscaras, ação em unidades físicas, agenda e paridade, orçamento e contagem sem atribuir crítico/diagnóstico ao Rust. Perdas multi-hold, REINFORCE, verificação acelerada e ligação WASM permanecem nas etapas seguintes.

## Checklist do Apêndice E

| Item | Evidência |
|---|---|
| 1 | GPI direta usa interface interna própria com RK4 retido e adjunto. |
| 2 | Trabalho Rust em lotes distinguido de critic, Adam e diagnóstico em Python. |
| 3 | Gradiente físico e composto verificado por diferenças finitas em 1, 2 e 8 subpassos. |
| 4 | F9 migrou parecer à árvore rebaseada com seis blobs idênticos e mais 864 adjuntos comparados à referência escalar. |
| 5 | Fontes e testes isolados em F6, mais handoff; sem Worker ou configuração padrão. |
| 6 | Gate Python 42/42, Cargo 10/10, native e Wasm, Ruff e governança. |
| 7 | Sementes, agenda B1/B5, escala física, resultados em contato e paradas inválidas preservados. |
| 8 | Ações assimétricas e custos unitário, quadrático e simbólico nas verificações. |
| 9 | Medição exploratória separada de treino nativo B1/6D; não promove nenhum perfil. |
| 10 | Não cobre elipse terminal, desempenho no navegador ou integração de despacho público. |

## 5. Revisão independente

- Revisor independente: F9, separado da autoria F6.
- Commit SHA auditado: 8c902c5887ba2df58326a7425cc796b35d19d500; árvore 4815cded4f51496e545201931fca501f293107ff idêntica à de addc1e8dd74c7160c94a53f4599a0309f30fb192.
- Data (UTC): 2026-12-21.
- Veredito F9: accepted para GPI direta híbrida, alvo em caixa e adjuntos internos.
