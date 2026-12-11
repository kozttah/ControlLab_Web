# Handoff F9 — WP-MNT17-10-F8-CHARTS

Refatoração compatível avaliada sobre o código aceito em `WP-MNT17-09-F8-WORKSPACE`. O candidato F8 separa primitivas de geometria, inspeção/interação e estilos; a cópia do novo CSS na distribuição é ajuste F9 à parte. Não há mudança de método, schema, CSP ou formato de exportação.

## Checklist do Apêndice E

| Item | Evidência independente |
| --- | --- |
| 1. | Preservados os 65 nomes públicos da fachada, incluindo tipos, funções de inspeção, marcadores, limites e exportações. Typecheck de toda a aplicação e da frente passou. |
| 2. | As 79 declarações de topo do gráfico são equivalentes via AST (ignorando apenas a visibilidade necessária entre módulos); permanecem os mesmos limites, escalas, comportamento de datatips e diagnósticos. |
| 3. | Testes de limites finitos, escalas discretas centradas e relação de aspecto usam resultados definidos independentemente da implementação. Nenhum algoritmo científico ou solver foi alterado. |
| 4. | Comparação byte a byte: CSS antigo igual à concatenação do compartilhado com o CSS das bancadas. A ordem dos links permanece compartilhado antes de bancadas; 60 amostras de propriedades computadas do Chromium (10 elementos, 3 larguras, 2 temas) coincidem. |
| 5. | Sete caminhos do candidato F8 dentro do ownership; diff limpo; nenhuma fixture/oráculo alterada. Guarda de HTML dinâmico identifica os mesmos 205 pontos. Alteração separada F9 de empacotamento necessária para incluir a folha na distribuição. |
| 6. | Quatro testes independentes Chromium/Pyodide reais passaram: ponteiro, teclado em celular, datatips e exportação SVG no fluxo R-23, e cálculo com a rede desligada. Sem alteração Python. |
| 7. | Sem migração de objetos ou mudanças em validações, contratos e versões. O novo arquivo CSS segue o mesmo manifesto/Service Worker sem exceção adicional. |
| 8. | Gate independente: 192 testes F8 sem skips; 47 ativos verificados no build. Em reload apenas pelo Service Worker (servidor desligado e cache HTTP limpo), CSS novo retornou 200 com SHA-256 `adb75a49809ecb06855f0501e6c535ef94cde9d8d25cf3d86cb5fa192a3310d3`, igual ao manifesto. |
| 9. | Sem alteração em controles experimentais, legendas, avisos ou proteção R-23. Não se declara ganho de desempenho. |
| 10. | PNG: na base e no candidato, Chromium bloqueia igualmente a leitura de imagem `blob:` pelo CSP vigente. Preservação de comportamento confirmada, não sucesso do download. Recomenda-se defeito corretivo separado, com regressão de navegador, sem flexibilizar a política nesta refatoração. |

## 5. Registro de aceite

- Revisor independente: F9, checagem AST, build e Chromium real em checkout separado.
- Commit SHA auditado (F8): `0cd9f8c96c795dc111f2acbaadc96f28c59ba9b2`.
- Base de código: `2f8ecf50718e5c6592c247ccc5d9dfd507035261`.
- Condição de integração: empacotar a folha de bancada em `app/styles_workspace_benches.css` no build F9, conforme artefato testado.
- Data (UTC): 2026-12-11.
- Veredito F9: accepted.

Verificação independente F9 na árvore integrada: 9 oráculos de montagem/composição, 4 testes reais de segurança e prefixo Pages, 47 ativos verificados e inventário DOM inalterado.
