# Handoff — WP-P13-POINT-GPI

## Escopo
GPI **convencional**, explicitamente solicitada em Rust/WASM, com LQR terminal. A mesma operação de treino comprova integração RK4 de domínio, avaliação da elipse e forward/VJP da MLP na etapa `gpi`. Ajuste e validação do crítico, propostas de Gauss–Newton e diagnóstico continuam em Python. O Automático, a rota caixa e a GPI direta não foram reclassificados.

## Checklist de aceite

| Item | Evidência |
| --- | --- |
| 1 | A F9 reaplicou os três patches na base `994083b` e encontrou a árvore exata `a02a22ee379abcf673132db2efd7f07ed14491e9`. |
| 2 | Build fresco (48 ativos), mypy (192 fontes), TypeScript, Ruff, formato, DOM e governança passaram. |
| 3 | A F9 rodou 22 testes F1/F6 focados; F7 rodou 144 testes de unidade. |
| 4 | A mesma etapa `gpi` no Chromium efetivamente comprovou os quatro grupos obrigatórios (RK4, LQR, MLP forward e VJP MLP). |
| 5 | Contorno zero, método omitido e política ator; contorno quadrático, GN em Python e enumeração: pesos e trajetórias em paridade com a referência. |
| 6 | O valor quadrático do contorno é preservado na cauda tanto em busca escalar quanto em lote; logit bruto e regras do GPI não foram substituídos pela VI. |
| 7 | Cancelamento após VJP da MLP não comita Adam. Gradiente inválido preserva pesos e slots; replay RPC permanece reproduzível. |
| 8 | Cinco jornadas Chromium positivas independentes incluindo compatibilidade de caixa, refit R+B e cancelamento/reinício. |
| 9 | Três jornadas negativas independentes com Wasm 404 e exportações parciais, sem falso aceite ou promoção do Automático. |
| 10 | Simulação e diagnóstico em Python não se passam por cálculo Rust do GPI. Não há medida de ganho nem aceite de Firefox neste pacote. |

## 5. Revisão independente

- Revisor independente: F9, separado das autorias F1, F6 e F7.
- Commit SHA auditado: 7798e1c150e90466bd78b122696b5f21eacb7fb5
- Data (UTC): 2026-12-21.
- Veredito F9: accepted na árvore idêntica ao candidato local `4c75a88449499463d516101e34d206dcfe39d3ca`.

A GPI direta e o fechamento do COV15 ficam fora deste aceite.
