# Handoff — WP-P13-POINT-GRID

## Escopo

Correção solicitada para que o modo Rust/WASM explícito da malha com alvo por ponto componha integração de avanço, Howard e LQR terminal na mesma síntese. O estêncil permanece em Python. O Automático e a seleção anterior ficam inalterados. Esta entrega não fecha o COV15 e não se aplica ao treinamento sem malha.

## Checklist de aceite

| Item | Evidência |
| --- | --- |
| 1 | A F9 reaplicou ambos os patches na base `6d153f5` e obteve a árvore exata `725382b324896fcc8ae54de8c0ce88ee5d69b990`. |
| 2 | Build completo com 48 ativos, typecheck, checagem DOM, Ruff e formatador passaram. Mypy passou nos 190 arquivos do gate. |
| 3 | 24 testes F1 e dois testes da ABI de Howard passaram na revisão independente. |
| 4 | Chromium real: mesma síntese uniforme teve avanço, Howard e terminal executados em Rust; o estêncil foi registrado como Python. |
| 5 | Chromium real: malha adaptativa local 2D refinou e registrou os três grupos na síntese. Casos adicionais: uniforme terminal zero e tensorial 1D quadrática, esta última parando no primeiro nível pelo indicador. |
| 6 | Ações, valor inicial interpolado fora dos nós, trajetórias, custos e paradas coincidiram com a referência Python nas tolerâncias dos testes. |
| 7 | Howard recebeu os valores terminais por sucessor. O teste binário distingue valor quadrático de contorno zero. |
| 8 | Três jornadas Chromium positivas, incluindo cancelamento/reinício e token, e duas recusas com 404 Wasm real. Automático permaneceu Python nos perfis de ponto testados. |
| 9 | Em 5D e 900 mil pares, a estimativa combinada excedeu a RAM permitida; a recusa veio antes dos adaptadores. Validado também Picard, solução parcial e erros tipados sem repetição indevida. |
| 10 | A F9 normalizou só as três referências de um nome local no guard de memória de R3; a AST restante coincide com R2. A evidência Chromium é de R2; não foi repetida pela F9 após o ajuste exclusivo de tipagem. |

## 5. Revisão independente

- Revisor independente: F9, distinto das autorias F1 e F7.
- Commit SHA auditado: 58829aaf8f5a31697b0fa5c3ed119b7972a3f0b9
- Data (UTC): 2026-12-21.
- Veredito F9: accepted na árvore exata, equivalente ao candidato local `e4eecc678cd8149e463c853fe59a1893896622df`.

O aceite não reivindica aceleração, uso em Firefox, cobertura terminal em 3D ou mudança no Automático.
