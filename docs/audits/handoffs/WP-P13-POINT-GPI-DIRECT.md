# Handoff — WP-P13-POINT-GPI-DIRECT

## Escopo
GPI direta explicitamente solicitada em Rust/WASM com alvo por ponto LQR. A integração respeita o domínio e a elipse real. O crítico de política fixa não recebe crédito de adjunto; no ator, o adjunto de dinâmica retido e a VJP da rede são observados. O diagnóstico continua em Python. GN e aquecimento da GPI direta permanecem incompatíveis. Não amplia seleção automática nem fecha COV15.

## Checklist de aceite

| Item | Evidência |
| --- | --- |
| 1 | A F9 reaplicou os três patches na base `512fa27` e obteve a árvore exata `37e318a3fecaec5cb6605284db5bc8e13b2e5060`. |
| 2 | Build fresco (48 ativos), typecheck, Ruff, formato, DOM e governança verdes. Mypy 193 fontes e suíte F7 144/144. |
| 3 | F1/F6: 24 testes focados independentes e oráculos zero/quadrático de diferenças finitas com ações assimétricas. |
| 4 | `critic_fixed` no Worker provou RK4, terminal LQR e forward de política MLP na mesma operação, sem VJP ou adjunto retido do ator. |
| 5 | `actor_direct` provou domínio, LQR, fita, adjunto retido e MLP forward/VJP. O diagnóstico referência não credita essas fases. |
| 6 | Pesos, trajetórias e dois blocos/cronogramas B1/B5 ficaram em paridade com Python nas tolerâncias congeladas. |
| 7 | Cancelamento após VJP MLP preservou o ator bit a bit no oráculo nativo; cancelar e reiniciar no Worker também passou. |
| 8 | Quatro jornadas positivas no Chromium, incluindo recusa de GN e aquecimento nessa rota. |
| 9 | Quatro jornadas negativas isoladas (404 e ausência de exportação de domínio, terminal ou VJP retido). Sem o marcador confiável não se credita GPI direta. |
| 10 | Auto ponto permanece Python. O aceite não comprova aceleração, Firefox nem cobertura plena. |

## 5. Revisão independente

- Revisor independente: F9, separado das autorias F1, F6 e F7.
- Commit SHA auditado: 38a88d8ca41861057b776983702ccf5284601a7f
- Data (UTC): 2026-12-21.
- Veredito F9: accepted para a árvore idêntica ao candidato local `a24ddf8b6c674c9de8a196bc88a110ecea8b05c5`.
