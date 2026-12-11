# Handoff F9 — WP-MNT17-09-F8-WORKSPACE

Refatoração limitada ao Workspace. O candidato deriva diretamente do conteúdo já aceito pela F9 em `WP-MNT17-08-F8-VIEWS`; a integração ainda precisa preservar esse aceite no estado. A vista continua responsável pelos listeners e pela inserção no DOM; seleção, ações e cartões ficam em módulos.

## Checklist do Apêndice E

| Item | Evidência independente |
| --- | --- |
| 1. | Mantidos os 13 exports da fachada com comparação AST. Typechecks do produto e da frente estão verdes. A seleção composta reúne papéis na ordem de origem, deduplica por chave de revisão e prioriza objeto registrado. |
| 2. | Comparação independente das quatro rotinas extraídas confirmou os mesmos corpos após substituição do receptor, inclusive encaminhamento de revisão histórica, filtros de atuadores e encaminhamento de falha via `presentError`. |
| 3. | Algoritmos de controle não foram alterados. Três testes focados exercitam seleção e deduplicação, rota LMI com revisão explícita e cartão com rótulo escapado e coeficientes em pt-BR. |
| 4. | Comparação AST independente confirmou os mesmos blocos de construção de cartões de datasets, modelos e controladores, e as 159 ocorrências literais de markup do Workspace permanecem exatamente iguais. |
| 5. | Cinco caminhos permitidos em `web/app/` e `tests/unit/f8/`, diff limpo, sem mudar fixtures de referência, tolerâncias nem tests existentes. Guarda de DOM confirma exatamente 205 locais legados, sem novos. |
| 6. | Evidências Chromium/Pyodide 158.0.8127.0, 3 de 3: comparação contínua com replay/restauração, criação e comparação discreta de planta nativa com dt 0,2, persistência .ctrlab de LMI. O SHA-256 registrado nos relatórios coincide com o manifesto da build F9 reconstruída. |
| 7. | Sem schema, Estado ou migração. Não se alteraram modelos canônicos, código Python ou biblioteca de persistência; preservadas restauração e referências por ID e revisão. |
| 8. | Gate de aceite do produtor: 190 testes F8, zero skips; três testes focados também repetidos isoladamente pela F9. Build F9 verificou 46 ativos. Manifesto das jornadas: `e7f71102de7817acaa790b9216ef34a49d5d5f66d4c78d06f0c72f011b9d3868`. |
| 9. | Nenhuma alteração em rótulos de maturidade, alertas, templates, números apresentados nem regras de habilitação experimental. |
| 10. | Sem bloqueador no escopo. O aceite não mede desempenho nem homologa outros navegadores e não substitui CI integrado. |

## 5. Registro de aceite

- Revisor independente: F9, checkout isolado e comparação dos artefatos.
- Commit SHA auditado: `2f8ecf50718e5c6592c247ccc5d9dfd507035261`.
- Base de código: `75205ff13f8e1f14edd09731a54532915ca0ace9`.
- Data (UTC): 2026-12-11.
- Veredito F9: accepted.
