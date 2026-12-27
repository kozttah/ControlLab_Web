# Fase 13 — observação física exploratória Q01 (27/12/2026)

Registro histórico passivo, não é o handoff de aceite RVTPH04. A observação precede a autorização do coordenador para investigar o ator residente. Referência: pacote RVTPH03 aceito, source `e22c62057ab632d5f8aa863d500f02673bd5fc7b`, tree `63f43493d90607d0faecac59a999579cf04b37f1`, bundle-manifest `67e60ffc7b1103ba421d6a25a9e9c46dfd85a242d2901668e9d8f44bfc132fc5`. Relato sanitizado; não inclui recibo bruto, dados pessoais, endpoint privado, device identificador, tokens ou parâmetros do modelo.

Um ensaio observado em navegador móvel Chrome 159, adaptador ARM hardware_candidate com fallback=false reportado, dispositivo físico autodeclarado; ordem única P/R/G, página hospedada HTTPS (secure=true), **isolated=false**. Não há cinco tripletas balanceadas, dispersão/IQR/mediana, comparação audit vs lean no dispositivo ou atestação externa formal; portanto não há qualificação de desempenho nem disposição do Automático.

| Braço | Treino (ms) | Núcleo incluindo setup/cleanup (ms) | Parede por braço (ms) |
| --- | ---: | ---: | ---: |
| Python FP64 | 287625 | 287626,3 | 293989,7 |
| Rust/WASM híbrido FP64 | 31259 | 40059,8 | 47128,3 |
| WebGPU seletivo | 5922,9 | 15457,9 | 21889,8 |

Razões observadas P/G: 48,56 no treino; 18,61 no núcleo; 13,43 parede. R/G: 5,28 no treino; 2,59 no núcleo; 2,15 parede. A parede por braço exclui a bateria posterior (29,1038 s). Primeira tripla não caracteriza partida fria verificável.

Todos os braços fizeram 40 updates, 960 relógios Adam, 66.816 origens e 469.422 candidatos, sem fallback silencioso; Python FP64 vs Rust híbrido allclose máx. 4,44e−16. Rust: 8.512 batches VI e VJP nativos, bridge copies 431.613.344 B. GPU: 4.126 dispatches, 960 minibatches, 286 chunks, 82 validators, 319.172 B upload e 713.536 B download. Quatro trajetórias em cada braço chegaram, permaneceram e completaram janela, admissíveis/finitas, custos [0,54; 0,36; 0,36; 0,54] e hashes idênticos nos três; baseline zero 0/4. Cleanup registrado. Os números de memória/bytes de trânsito não medem heap físico.

F9 leu integralmente o recibo e executou o validador original inalterado contra manifesto original: componentes `validate_arm` (todos três), `validate_quality`, `adapter`, `same_identity` passaram, porém o gate completo `validate_receipt` rejeitou corretamente `browser identity` por `isolated=false`, sem simular atestação externa. O resultado justifica investigar o ator, não qualifica GPU, não satisfaz PH04 nem muda seus critérios. RVTPH04 permanece PENDING, exigências de seu pré-registro preservadas, sem promoção pública/Auto/stable ou generalização a outro sistema/dispositivo.
