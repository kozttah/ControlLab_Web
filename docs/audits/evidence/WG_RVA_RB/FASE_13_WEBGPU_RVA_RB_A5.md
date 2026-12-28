# F9 — RVB06 A5: validação curta completa de B e R+B residentes

**Parecer: accepted**, exclusivamente para o WorkPackage `WP-P13-WG-RVB06-F9-RB-SHORT`, trilha privada experimental de Worker software. A1–A4 permanecem ND históricos, sem reclassificação. Não é aceite de produção, Auto, hardware, desempenho temporal, qualidade de política ou treino completo R80.

## Identidade e verificação

- Candidato `b1bce0b3ac4fa98dffd7793758d0ab75d6e9dd96`, árvore `542975927d129050bad80991b9ec8e7557ce7fa0`, manifesto `edebacab22807d1e0db7417358afabbc1aa9c4cbca27bba99fc659ae401978cf`. Checkout detached limpo F9 e comparação byte a byte com candidato prospectivo aprovados. `source_gate.verify(environment=True)` validou 273 caminhos, 252 antecedentes, 18 reversões históricas, A1=8/A2=10/A3=11/A4=7. Os 11 bundles de 14 pins e os cinco canários foram reconstruídos offline com identidade A4; fixtures, Worker e produtores idênticos A4.
- [Run 52396553534](https://github.com/kozttah/ControlLab_Web/actions/runs/52396553534), job `162074100117`, tentativa 1, todos passos concluídos com sucesso (inclusive literal do WP e upload). Artefato `18093327656`, ZIP 16419 B, SHA256 `3c5e6c3f7328b289cc7cb34a13929eb43beb82e50a3534cd0b9c31e7170cf4ac` recalculado igual ao remoto. Só contém `receipt.json` 86582 B SHA256 `d656fe5ffefab2e338f0d59111b0e03472794248d5f3a1154c2b238ba3ff365c`, `status.json` 97 B SHA256 `764b42ff46187d7a7faf71e1c6c9b6d4d026187f3b6a4fe3bb6ccda3266ce1d5`.
- F9 baixou o artefato e reexecutou independentemente `source_gate.verify(environment=True)` e `check_receipt.validate(receipt, verified_source)` em checkout exato; retornou **accepted**. Status complete/success true e hardware/qualified/full_r80 false. Nenhum novo treinamento foi executado pela auditoria.

## Resultados científicos e nativos

Pré-compilação: 18/18 módulos, 38 eventos, nenhuma alocação/dispatch/map/pipeline, cleanup. Três canários nativos: zero B (clock3, skip exato, gradiente zero), B e RB não unitários (clock4, um update), 11 dispatches cada. Erros FD máximos nos dois não unitários `1.5160732044772196e-11`, `2.3478524679987345e-11`. As 8 lanes positivas completaram duas épocas cada, 384/384 minibatches e atualizações Adam, zero skips; 192 batches auditados, todos com B não trivial. Pares lean/audit exatamente iguais em teacher/witness/network/checkpoint pack/clock, quatro pares independentes. Cada seed usa o mesmo teacher nos quatro perfis; onze source digests frescos conforme checker.

| Seed | Perfil | B época 1 → 2 | R época 1 → 2 | Guardas DS auditadas |
|---:|---|---|---|---:|
| 0 | B | 0.06384514 → 0.04948311 | 0 → 0 | 7 |
| 0 | R+B | 0.06399118 → 0.04992452 | 0.56992555 → 0.48188585 | 18 |
| 9 | B | 0.06297083 → 0.05309382 | 0 → 0 | 14 |
| 9 | R+B | 0.06283010 → 0.05390681 | 0.56831437 → 0.49065268 | 15 |

Cada linha representa o par lean/audit. A comparação por minibatch usou raw64/represented64/ordered32, stock independente, ramos, máscaras, gradientes, momentos, pesos e Adam conforme pré-registro. 54 guardas DS passaram no limite original de magnitude 1e-9 com o oráculo de entrada correta; zero divergências de sinais (inclusive distantes) nas três referências. Exceção terminal previamente definida: 2017 ocorrências raw64 e 2017 represented64, zero ordered32; nenhum relaxamento nonterminal. Erro absoluto máximo global das métricas auditadas `4.789692735762685e-7`; exemplos:

| Métrica | Erro máximo |
|---|---:|
| q raw64 | 3.2418046702620273e-7 |
| gradiente B raw64 | 6.542859275638496e-9 |
| gradiente combinado raw64 | 1.1012170447743941e-7 |
| parâmetros pós-Adam raw64 | 5.931124413827149e-8 |
| momentos pós-Adam raw64 | 2.0000835487810065e-8 |
| variâncias pós-Adam raw64 | 1.7580101263625636e-10 |
| score gradiente condicional | 3.948807716369629e-7 |
| replay Adam com gradiente observado | 0 (exato) |

Drift FP64 sequencial diagnóstico máximo `3.547341810294924e-7`; sem inferência de qualidade global de controle.

Oito fontes positivas: 320 atualizações crítico, 7680 minibatches, 328 snapshots, 2288 chunks teacher, 13728 despachos teacher, 33008 dispatches totais, 7152 maps, 2554016 bytes upload, 298629632 download. Ator positivo separado: 3472 dispatches (193/241 por época lean/audit), 24 maps/copies/submits, 80 pipelines, 56 writes, 136288 B upload, 10736512 B download, 10604160 B de audit + 132352 B de checkpoint. Teacher transferido 8 vezes, zero uploads teacher, 16 selos; handoff 24 dispatches, 16 maps, 80 copies, 1065280 B download, zero upload. 112 buffers próprios ator criados/120 destruídos incluindo teacher transferido; 8 devices destruídos. Reserva modelada seed0 lean79914264/audit95816472 B; seed9 lean79914744/audit95825016 B. Cada sessão source fechada, cleanup, admissões e recusas integridade verificadas. Contagens não incluem os três negativos nem canários.

Negativos (fresh, excluídos do roster positivo): cancelamento real após epoch1, zero dispatch segunda; device loss real após submit segunda, 193 dispatches, 0 readbacks, duas chamadas destroy; bad-pack com NaN realmente injetado, 193 dispatches, 1 tentativa readback, invalid_readback. Todos retiveram exatamente epoch1/pack/network/clock previamente esperado, fonte congelada e cleanup. Não houve publicação parcial de segunda época.

## Limites e decisão

A4 diagnosticou falha no auditor de magnitude DS; A5 apenas corrige a identificação da entrada e adiciona rótulos host. O CI A5 completo comprova paridade e execução de treino curto B/R+B na trilha privada software Dedicated Worker Chromium151/SwiftShader e nada além disso. C/D/E, GPI, EPI/MEPI, produto, stable, Auto, hardware físico, desempenho, qualidade de política, treinamento R80 completo e release seguem expressamente fora do aceite. Nenhum resultado de dispositivo móvel ou dado pessoal faz parte deste documento.
