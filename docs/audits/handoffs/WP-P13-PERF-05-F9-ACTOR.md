# Parecer independente F9 · WP-P13-PERF-05-F6-ACTOR

Base `0013a2b4d1cfc78bb38d21aa7096c2b3770fcdc3`, árvore `d23ab289acd2222a87bb76254aadbdd9716c9e07`, patch SHA256 `801fb624dffaa39c45054d75f303bed07cfee52434c23fba2c2ff92a9acec0c1`.

A cadeia exata, em checkout independente: Cargo 10/10, build release wasm32 e pytest 18/18 sem skip. Ruff check e Ruff format dos quatro .py alterados, e diff --check passaram. O mypy integral de CI A passou na execução completa e na rechecagem incremental.

Contraprovas independentes da F9:

- Forward 3→2→3→2 e VJP para entradas e parâmetros, cotangente na saída tanh ou no pré-tanh. Fórmulas NumPy independentes confirmam derivada nula exatamente na quina da ReLU, ramos ativos/inativos e fator tanh. Adjunto de trajetória confirma soma no estado físico, escalas não unitárias e fator harmônico para cauda zero, interna e um.
- Loss D ao longo de três passos com dinâmica acoplada, fronteira do domínio e alvo: valores e todos os gradientes concordam com diferenças finitas e referência escalar. Inclui partida dentro do alvo, contato durante a trajetória e saída inadmissível; registrou 9 lotes de forward da rede, 6 de VJP da rede e 3 adjuntos de trajetória realmente executados. Cancelamento antes do kernel e recusa simulada não geram crédito Rust.
- Treino por contrato em R+B, R+C+E e R+B+C+D+E, custo simbólico com dois atuadores e GN ligado e desligado: pesos de crítico/ator concordam com referência Python, tolerância relativa 1e−8 e absoluta 1e−9. Contagem de trajetória positiva somente com D.
- Binário wasm32 real sob Node: executei diretamente um forward, um VJP e um adjunto de trajetória com valores de referência independentes; rejeitou lote superior ao limite e flags inválidos. O produto Web continua usando a ABI anterior até a integração WP06. Sem alegação de desempenho, qualificação automática ou cobertura de dispositivo/browser nesta etapa.

## Checklist do Apêndice E

| Item | Área | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API | ABI | Três novos símbolos opcionais, ABI prévia preservada e validação de dimensões/flags. | CONFORME |
| 2 | Diagnósticos | Provas de chamada | Chamadas observadas em forward, VJP e trajetória; negativos explícitos para recusa e cancelamento. | CONFORME |
| 3 | Matemática | Oráculos | Gradientes analíticos da rede e diferenças finitas no loss D físico. | CONFORME |
| 4 | Independência | F9 | Referências fechadas e diferenças finitas externas ao kernel, mais teste escalar e chamadas independentes ao mesmo binário. | CONFORME |
| 5 | Ownership | F6 | Somente módulos, testes e handoff autorizados; sem alteração de fixtures ouro. | CONFORME |
| 6 | Alvos | Native e ABI Wasm | Paridade em CPython com Rust nativo; ABI Wasm realmente executada sob Node; integração browser adiada ao WP06. | CONFORME |
| 7 | Contratos | Migração | Pesos, snapshots, Adam, amostragem e diagnóstico mantêm o contrato; nenhuma revisão de esquema. | N/A |
| 8 | Evidências | Reexecução | Cadeia 10+18, build, casos ativos, oráculos numéricos, negativos e limites documentados. | CONFORME |
| 9 | Produto | Maturidade | Nem seleção padrão/automática nem rótulos/UI são alterados. | N/A |
| 10 | Limites | Risco residual | Conexão da nova ABI, contadores do Worker e tempos pareados permanecem WP06 e WP07. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9, sem autoria do patch.
- Commit SHA auditado: `c8546a012910c80b38cba9a9c15a1034b7275351` (árvore `d23ab289acd2222a87bb76254aadbdd9716c9e07`).
- Data (UTC): 2026-12-20.
- Veredito F9: accepted exclusivamente no escopo WP-P13-PERF-05-F6-ACTOR.
