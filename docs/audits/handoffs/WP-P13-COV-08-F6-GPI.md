# WP-P13-COV-08-F6-GPI — F6 → F9

1. **Base e escopo:** main `2da0cb5ddaec08eb97a439dcbf53ffbfb268af60`. Somente GPI convencional declarativo com alvo caixa; não encaminha RPC, Worker, Auto nem altera API pública. `train_meshless_gpi(..., rust_gpi_kernels={vi_fn, network_forward, network_vjp})` é uma costura interna sem import de ctypes (o teste nativo injeta os três adaptadores existentes).
2. **Contrato numérico:** RVs do gerador e ordem de épocas/minibatches Adam intactos. Mesmo crítico sigmoide/ator tanh, warmup, cache/estimação de política fixa, sondas e bateria. Retenção RK4 existente, trapézio, alvos absorventes na origem e chegada ao fim da retenção. Variáveis e custos físicos.
3. **Busca:** agrupa propagação do ator, nominal e refletido, em ordem original, e reusa a transição do refletido se passar o teste de aproximação. Seleção, empates, rejeição do candidato, GN com stencil e line search originais em Python. Não substitui a busca da GPI pela busca (diferente) da VI. Mesmo ator congelado no cálculo dos alvos de cada época, mesmo registro lógico de propostas/avaliações.
4. **Partes no Python:** crítico, regressão do crítico, Adam, custo não unitário, classificação de rejeições/contato em bordas, tutor GN adaptativo, bateria ator/enumerada e relatórios. Não há ganho reivindicado para essas operações. LQR terminal, GPI direta e VI não aceitam este adapter. A composição com COV07 e ligação Worker seguem WPs posteriores; não há claim de produção ou navegador.
5. **Limites/proveniência:** blocos de até min(128, batch_size), até três propagações por ponto; reserva adicional conservadora de buffers avaliada antes de treino. Contadores internos de batches/rows Rust realmente executados, e linhas de fallback de classificação, custo Python, GN Python e eventuais fallbacks do ator. Ausência de operação não dá crédito a Rust. Cancelamento não é convertido em retry nem em sucesso. Reprova shape, tipo de máscara, estados não finitos na máscara válida e contato incompatível.
6. **Caracterização:** alvos e entradas de cada época, candidatos/ganho efetivo GN, razões de GN, pesos e vieses, maioria dos resultados/diagnósticos exceto relógio, inclusive trajetórias completas com subpasso de verificação diferente. Casos 6/12/20D, limites de ação assimétricos, custo unitário e simbólico, ator e enumeração, blocos não divisíveis, rejeição de saída, custo inválido e absorvente. Mesma referência Python existente, tolerância de comparação 1e-8, sem alterar oráculos ou gates. Fixtures incluem prova de GN aceito.
7. **Gates:** `cargo test --locked`, `cargo build --locked --release` nativo (necessário para o comparador), `cargo build --locked --release --target wasm32-unknown-unknown`, todos com manifest de optimal_control/rust. Executar testes `test_rust_grid_pipeline.py test_rust_training_pipeline.py test_rust_cov_gpi.py` e regressões `test_meshless_gpi.py test_reverse_gpi_gpi.py`; Ruff e mypy.
8. **Perfil exploratório CPython nativo, não WASM:** 5 pares alternados em cenário 6D de `fixture`, seed 9, 137 pontos, 3 épocas, 1 thread BLAS, tempo interno de treino. GN desligado ≈5,13× (medianas 282 ms → 55 ms); ligado ≈1,98× (518 ms → 261 ms), 860 propagações GN Python. Ambos: 20 batches e 1.057 linhas RK4 Rust, 274 linhas VJP ator Rust. Não é benchmark de aceite, não promove Auto, não inclui diagnóstico ou overhead de navegador.
9. **Reprodução do perfil:** carregar `tests/unit/f6/test_rust_cov_gpi.py` por `runpy.run_path`, chamar `fixture(gn=gn)` e alternar 5 vezes `gpi.train_meshless_gpi(p)` com `gpi.train_meshless_gpi(p, rust_gpi_kernels=KERNELS)`; registrar `training_seconds` e `gpi_kernel_counts`.
10. **Revisão solicitada:** executar gates em árvore limpa; revisar ordem/cache/cancelamento, contraste dos contadores com chamadas reais, fronteiras GN, diagnóstico independente e escopo híbrido. Este handoff não representa parecer de aceite.

## Checklist do Apêndice E

| Item | Evidência |
|---|---|
| 1 | Costura interna do RK4 e da rede do ator em lote, convencional com alvo em caixa. |
| 2 | Contadores distintos separam RK4/VJP Rust de custo, GN, crítico e Adam Python. |
| 3 | F9 reproduziu 3072 retenções adversariais e a política/diagnósticos do exemplo 20×4 GN. |
| 4 | Revisão separada do autor sobre rebase exato da main, mesmos quatro arquivos. |
| 5 | Fontes e testes de F6 mais handoff; nenhuma mudança Worker ou UI. |
| 6 | Cargo 10/10, native e Wasm release, 28 testes Python. |
| 7 | Agenda, sementes, ordem de catálogo e rota de referência preservadas. |
| 8 | Paridade em 6/12/20 estados, tratamento de fronteiras e sinais de parada. |
| 9 | Cinco pares CPython: mediana 5,06× GN desligado e 1,65× ligado; não promover perfil abaixo de 3×. |
| 10 | Alvo LQR, outros métodos, capacidade pública, tempo no navegador e alteração Auto não foram validados neste WP. |

## 5. Revisão independente

- Revisor independente: F9, separado da autoria F6.
- Commit SHA auditado: bfcf4743633c93846fae29af568f085ebdcf0cbf; árvore b00a4ec61bd908a65e8f70c6781bec9ecfeb6399 idêntica à de 6001c33ff67265066e37a9b6455c7f11b2d26cdb.
- Data (UTC): 2026-12-21.
- Veredito F9: accepted para a costura interna GPI convencional híbrida e alvo caixa.
