# Handoff — WP-P13-COV-14-F8-UI

## Escopo
A interface separa a seleção do usuário, a disponibilidade e a execução comprovada por operação. Mudar só o motor não invalida a política. O arquivo guarda a preferência e a procedência histórica de forma independente.

## Checklist de aceite

| Item | Evidência |
| --- | --- |
| 1 | Patch reaplicado pela F9 sobre a base exata `67853ee`, com a mesma árvore `6125d617b80f9e506827878ae40a2541d7db653d`. |
| 2 | Typecheck e seis testes do gate de aceitação passaram. |
| 3 | Build fresco com 48 ativos; inventário de 205 entradas DOM sem novos sinks. |
| 4 | Chromium real com viewports de 1180 e 390 pixels. |
| 5 | Síntese em Rust confirmada e distinguida do motor solicitado. |
| 6 | Simulação solicitada em Rust exibiu execução híbrida: 16 ações Python e 16 integrações Rust. |
| 7 | Troca para Python preservou o token da mesma política e a simulação alcançou o alvo. |
| 8 | Arquivo gravou preferência Python e procedência Rust; reabertura não restaurou token obsoleto. |
| 9 | Malha adaptativa mostrou tempos medidos por etapa, sem atribuir todo o cálculo a Rust. |
| 10 | Preparar o motor não conta como execução. Perfis Auto e roteamento não mudaram. |

## 5. Revisão independente

- Revisor independente: F9, separado da autoria F8.
- Commit SHA auditado: b9d3f73fc89bdd3ab08df64e256f9d42b3aca729
- Data (UTC): 2026-12-21.
- Veredito F9: accepted para a árvore idêntica à do candidato avaliado `028d3f4f952c8cb3f5f1837ab20e2a2109098548`.

O aceite não é medição de desempenho, resultado em Firefox ou teste em dispositivo móvel físico.
