# Parecer independente F9 · WP-P13-PERF-01-F6-MASK

**Decisão: accepted**, limitada ao mascaramento de custos de linhas inadmissíveis no caminho harmônico em lote. Base publicada `e1c9de12f33defe33a84e7899b5e22903936aadf`; candidato F6 auditado (árvore de conteúdo): `adbfc478516d3c0a6d26144c1e07e017ddd5536a`.

## Evidência independente

Em checkout isolado, a F9 aplicou o patch exato da F6, confirmou apenas `harmonic_batch.py` e o correspondente teste unitário na área permitida e executou `git diff --cached --check`. Compilador Linux x86-64 Rust 1.100.1; Cargo e alvo wasm32-unknown-unknown instalados separadamente. A cadeia de aceite, sem skips: `cargo test --locked` na crate (10/10), `cargo build --locked --release --target wasm32-unknown-unknown` na mesma crate (sucesso), e os três arquivos de pytest do pacote (15/15, incluindo as três verificações com a biblioteca Rust nativa realmente executada, em 4,96 s).

No ensaio independente, um lote com uma linha válida de `xdot=u`, custo constante e uma linha inviável com +∞ e cauda saturada em 1 reproduziu na base a retomada escalar indevida. No candidato o mesmo lote passa sob aritmética estrita, inclusive a proposta GN, sem retorno escalar: cinco chamadas em lote de avanço e uma VJP pelo adaptador de teste. As expectativas foram calculadas à parte: para cauda 0,4 e custo 0,2, valor `(0,4+0,2·0,6)/(1+0,2·0,6)`, derivadas `0,1/(1+0,2·0,6)^2` e `0,02/(1+0,2·0,6)^2`; a linha inviável continua com valor-sentinela 1 e derivadas nulas. O teste F6 também cobre custo quadrático, comparação escalar, GN ligado/desligado e erro genuíno.

## Limites e rastreabilidade (Apêndice E)

Contrato, esquema, custos de linhas válidas, critérios de admissibilidade, precedência de falhas, cancelamento e distinção Python/Rust não são alterados. Não houve alteração em fixtures, limites ou tolerâncias existentes, nem no produto/UI. O aceite cobre o caminho numérico nativo e a compilação Wasm, não uma execução da rotina no navegador. Encaminhamento real pelo Worker, falha sem Wasm e velocidade por perfil dependem dos pacotes seguintes; este parecer não qualifica seleção automática, rollout, desempenho no navegador ou dispositivo físico.

## Checklist do Apêndice E

| Item | Área | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API | Contrato | A cadeia mantém a ABI e passou pelos testes nativos de crítico, ator e refit; nenhuma API pública mudou. | CONFORME |
| 2 | Diagnósticos | Falha e resultados | Máscara e sentinela foram verificadas pelo oráculo; o teste F6 preserva o tratamento de erro genuíno. | CONFORME |
| 3 | Testes analíticos | Harmônica | O oráculo F9 avaliou valor e derivadas por fórmulas fechadas e reproduziu a falha na base. | CONFORME |
| 4 | Não circularidade | F9 | O ensaio independente usou dinâmica linear e expectativas calculadas antes de executar o candidato. | CONFORME |
| 5 | Ownership | F6 | Diff restrito ao módulo F6 e ao teste novo F6; nenhum ouro, tolerância histórica ou mock preexistente foi alterado. | CONFORME |
| 6 | Execução | Perfil anunciado | CPython com Rust nativo verificado, e artefato wasm32 compilado; nenhum perfil Web é habilitado por este pacote. | CONFORME |
| 7 | Schemas | Migração | Não houve alteração de schema ou versão. | N/A |
| 8 | Evidências | Reprodutibilidade | Cadeia exata com 10 casos Cargo, compilação wasm32 e 15 casos pytest; condições do oráculo e contagens nas seções anteriores. | CONFORME |
| 9 | Maturidade | UI | Nenhum rótulo nem seleção de motor foi alterado. | N/A |
| 10 | Limites | Risco residual | Envio real pelo Worker, recusa sem Wasm e ganho de tempo seguem registrados nos pacotes seguintes, não cobertos por este parecer. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9, sem autoria do patch.
- Commit SHA auditado: `3ca130f13f2c7e43a6a82a0485fca2f38681a35f` (árvore `adbfc478516d3c0a6d26144c1e07e017ddd5536a`).
- Data (UTC): 2026-12-20.
- Veredito F9: accepted, exclusivamente no escopo WP-P13-PERF-01-F6-MASK.
