# Handoff — WP-P13-POINT-VI-REFIT-RB

## Escopo
Refinamento explícito da VI com alvo por ponto LQR, para R, B ou R+B. O professor reutiliza o crítico congelado; não há nova avaliação do crítico. Gauss–Newton e diagnóstico permanecem Python. O modo Automático, as perdas adicionais, a GPI e o fechamento do COV15 não mudam.

## Checklist de aceite

| Item | Evidência |
| --- | --- |
| 1 | A F9 reaplicou os três patches na base `32249ba` e reconstruiu a árvore `68c6af70bc4d54479cdd80ab12f1ca65b5fd9d47`. |
| 2 | Build fresco com 48 ativos, 25 testes focados, TypeScript, formato, Ruff, DOM e governança passaram. |
| 3 | Cinco jornadas Chromium positivas e três negativas passaram no Worker real. |
| 4 | O professor comprovou RK4 de domínio, adjunto retido e avaliação LQR na mesma etapa. |
| 5 | R isolado registrou MLP no ator, sem crédito indevido de integração ou terminal. |
| 6 | B e R+B comprovaram no ator integração e adjunto de domínio, elipse e MLP. O oráculo científico validou também o gradiente físico no contato. |
| 7 | Pesos, ações, estados e hash do crítico congelado ficaram em paridade com Python. |
| 8 | Cancelamento/repetição reais passaram. No cancelamento imediatamente após o VJP nativo, ator e crítico ficaram intactos. |
| 9 | 404 Wasm e ausência parcial de exportações falham explicitamente; Automático e perda E não são promovidos. |
| 10 | GN e diagnóstico executam na referência Python. O motivo agregado do diagnóstico não é falha das etapas do professor ou ator. |

## 5. Revisão independente

- Revisor independente: F9, separado das autorias F1, F6 e F7.
- Commit SHA auditado: 8f5565efa216de68e754b65582f8f325607d1f73
- Data (UTC): 2026-12-21.
- Veredito F9: accepted na árvore idêntica à do candidato local `38ed3ee2939ff213724d12b7feaf2737bac01f43`.

Não foram demonstrados ganhos de desempenho, Firefox ou suporte a C/D/E ou fluxos conjuntos.
