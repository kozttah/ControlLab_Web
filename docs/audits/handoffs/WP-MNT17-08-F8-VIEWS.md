# Handoff F9 — WP-MNT17-08-F8-VIEWS

O candidato é uma refatoração reversível da preparação das vistas de LMI, modelagem TS e espaço de estados. O estado da base confirma o aceite das dependências `WP-MNT17-02-F8-DOM` e `WP-MNT17-07-F7-PROTOCOL`. O veredito não equivale ao fechamento da fase e não dispensa o CI A–G.

## Checklist do Apêndice E

| Item | Evidência independente |
| --- | --- |
| 1. | A tipagem completa e a tipagem isolada F8 verificaram os consumidores. Preservados 9 exports públicos da vista LMI, 13 da vista de estados e 27 de modelagem TS, inclusive a distinção entre tipos e valores. |
| 2. | Erros de entrada, matrizes opcionais e DTO de observador mantêm as mesmas definições. Regressões verificam matriz irregular, ganhos integrais, portas e médias nominais; as jornadas usam o dispatcher real. |
| 3. | Nenhum método científico foi alterado. Teste escalar independente verifica a média dos vértices e a construção de `Ac=-3`, `Bc=[2,2]` e vínculos de portas. |
| 4. | Comparação independente pela AST TypeScript preservou 106 declarações: 40 LMI, 24 estados, 42 TS, ignorando somente a visibilidade requerida pelos imports. Foram movidas 8, 9 e 22 declarações, respectivamente. |
| 5. | Somente sete caminhos em `web/features/views/` e `tests/unit/f8/`; nenhum contrato, fixture de referência ou tolerância mudou, e `git diff --check` passou. A guarda de DOM encontrou exatamente 205 pontos legados, sem novos nem removidos. |
| 6. | Chromium/Pyodide real: 9 testes de derivação/registro TS, uso em LMI, composição e avaliação observador + PDC, SDP via LMI/DSL, persistência e interação de estado por teclado/móvel. O Python não foi alterado. |
| 7. | Sem novo schema, revisão de API, migração ou alteração no fluxo de persistência. A fachada de cada vista continua reexportando as funções e constantes historicamente públicas. |
| 8. | Gate do pacote: 187 testes F8, 0 skips. Três casos focados passam isoladamente; build verificou 46 ativos. Não se declara ganho de desempenho. |
| 9. | A AST das vistas, inclusive texto, renderização, acessibilidade e classificação de métodos, foi preservada. Separação por tela sem introduzir novos caminhos de execução científica. |
| 10. | Sem bloqueador no escopo; teste Chromium e execução TypeScript não equivalem a homologação de todos os navegadores. A publicação fica condicionada ao CI da branch de integração. |

## 5. Registro de aceite

- Revisor independente: F9, checkout isolado.
- Commit SHA auditado: `75205ff13f8e1f14edd09731a54532915ca0ace9`.
- Base: `ac5c42db3ef7bd50fd5d71ccef0d91cfb870fa1f`.
- Data (UTC): 2026-12-11.
- Veredito F9: accepted.
