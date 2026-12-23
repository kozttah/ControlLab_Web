# Fase 13 — disposição factual parcial (MAX híbrida), 23/12/2026

**Relatório intermediário; não é handoff de aceite de COV15, MAX20A, MAX20 ou da Fase 13.** Base de publicação `6b46719e22bcb7f49e2fbaf4583224cf193b2b83`: 365/389 WPs aceitos, 24 PENDING. MAX17A, MAX18A, MAX19A aceitos pelos respectivos gates independentes. MAX19A integrado em `13c5dd4dc2576c873de0cbac1bee73f09774e905`; CI A–G 8/8 aprovado e publicação confirmada em `6b46719e22bcb7f49e2fbaf4583224cf193b2b83` (correção exclusiva do publicador); smoke público F7 e verificação independente F9 aprovados. Stable permanece a referência `42a0811792c3f160f73b42e14dbf6de52f88e591`; não alterar. A autorização anterior do coordenador para trilha aditiva e cgroup **não dispensou COV15** nem autorizou alterações retroativas de critérios, roteamento ou dependências.

## 1. O que foi entregue

- MAX17A: inventário 62 casos (24 BOX, 9 Point, 2 VANT, 27 Ring), 38 regressões + 268 verificações de matriz (não 306 benchmarks). 132 casos funcionais históricos e 39 testemunhas C/H/E discriminadas. Reuso verificável JOINT04 (179 Worker, 108 suportadas, 54 recusas e 17 complementares; 476 RPCs) e ADAPT02 (1–3D; recusa 4/5D; retenção por limite). Complementos: 3D adaptativa atingiu tolerância (45→54 nós; defeito .0924635→.0833333); duas recusas 4/5D; e duas VI BOX 20D8 RBCDE (joint/refit; cinco RPCs, mesmas entradas preservadas). A tentativa V1 teve duas falhas e o comparador JSON-wire foi corrigido, sem alterar planta ou trabalho. Não confundir com seis recusas POINT 20D8 devido trimagem. [Handoff](handoffs/WP-P13-MAX-17A-F9-HYBRID-MATRIX.md).
- MAX18A: preservação do Automático (246/246 casos, 55 regressões + 191 novos, incluindo 144 combinações de VI/atores/perdas), rejeição de alegações de qualificação serializadas. Identidade integral da célula, do artefato e ambiente/hardware não observável hoje pelo roteador; nenhuma promoção nova. [Handoff](handoffs/WP-P13-MAX-18A-F1-HYBRID-AUTO.md).
- MAX19A: 31 testes Node distintos, sete e2e, quinze RPCs do navegador real; seleção persistida, solicitado/efetivo/etapa/contadores, crítica e ator da GPI direta distinguíveis, ausência real de WASM: Rust explícito recusado e Auto Python; não confunde suporte técnico com execução efetiva ou ganho. Gate V2 [51395321283](https://github.com/kozttah/ControlLab_Web/actions/runs/51395321283), manifesto 3ac8d79be4da61adeefafa44b7a522eb5ccbb16ad17989e2304a6d94e85ed143 (48 ativos), 31 casos distintos; seis legados reexecutados apenas para roster verificável. [Handoff](handoffs/WP-P13-MAX-19A-F8-HYBRID-UI.md). Aceite funcional independente; publicação posterior confirmada pelo [CI 51419970305](https://github.com/kozttah/ControlLab_Web/actions/runs/51419970305) 8/8 e [Pages 51432481935](https://github.com/kozttah/ControlLab_Web/actions/runs/51432481935), com o mesmo manifesto exato e 48 ativos únicos. F9 verificou diretamente tamanho e SHA-256 de seis arquivos críticos (app, service worker, Worker, wheel Python, WASM Rust e WASM Pyodide); stable intacta. Smoke público F7: Integrador 1D de tempo mínimo, Rust solicitado/efetivo na síntese, 17 nós, 3 ações, 51 pares, 1 iteração, resíduo zero, transporte Rust=1 e Howard Rust=1. Simulação da própria política: alvo em 0,5 s, V̄=0,333333, custo 0,5, execução híbrida com 16 ações Python e 16 linhas Rust válidas. Trocar a seleção futura para Automático preservou resultado histórico e não disparou nova síntese. Não é qualificação de desempenho nem promoção do Automático.
- Correção adaptativa independente: CI 51357879918 tentativa 2 (8/8), Pages 51386118609, preview publicada 594b4bc3. Smoke da galeria 2D: 102,542 s; nível 39, 91.663 nós, 183.139 células, resíduo nodal 5,17e−9, próximo nível recusado por limite de nós; defeito .287051 > .02, **parcial**, política retida e simulação atingiu alvo em .84375 s. [Auditoria](FASE_13_ADAPTIVE_RETENTION.md). Não é novo benchmark.
 
## 2. Matriz factual: por célula, não promessa de desempenho

Fonte congelada: [corpus de 62 registros, contadores por par, hashes DTO/fixtures, caminhos, pins, escopo e limites](../../tests/performance/rust_max_hybrid_corpus.json), [roster com hashes das fontes](../../tests/performance/rust_max_hybrid_roster.json), [matriz de evidências](FASE_13_RUST_MAX_MATRIZ_EVIDENCIAS.md). Manifesto das séries temporais `712680b0ab47127e40e25a6241c4d44e8bcc6414a7816374b238280e6ee14361` (48 ativos), Chromium 151.0.7922.34 em Worker. São resultados históricos com build/DTO/endpoint fixados, **não medição das revisões 13c5dd4/6b46719**.

P = Python; R = Rust/WASM solicitado; H = híbrido com execução do método principal Rust efetivamente verificada. P→P; R→H em braços pareados; nos Point suportados a validação exigiu principal + LQR terminal, não apenas contador auxiliar. Auto é política histórica do MAX18A, não partilha uma nova qualificação; H de síntese condicionado a suporte/ABI, disponibilidade não comprova execução; não inferir que cada fase de um método execute Rust. Pacotes BOX e VANT não abrangem LQR pontual. NE = não ensaiado nessa série, ND = ensaio sem dado válido; ambos sem valor inferido. IQR = Q3−Q1 das razões pareadas. Ganho >1 favorece Rust. Todas as memórias RSS/PSS permanecem NE/ND para essas séries; cgroup abaixo é medida independente da temporização quente e nunca convertida em RSS/PSS.

Host (parcelas Python, além de coordenação/validação/transferência): U uniformes; A geometria/estênceis adaptativos; G regressão crítico, residual/logit/Jacobiano e, quando GN, amortecimento/solve/trust/busca/decisão, diagnóstico; D coordenação treino, residual selecionado/diagnóstico (adjunto reverso/VJP Rust); V ajuste crítico, coordenação, diagnóstico e algumas linhas GN escalar host, conforme configuração; F precursor congelado Python fora do cronômetro e diagnóstico/coordenação; R coordenação/validação/diagnóstico do Ring, parcelas específicas não isoladas; — não aplicável. Os contadores completos por etapa e por braço são os do corpus vinculado.

| Perfil | Solicitado→efetivo | Host | Mediana P/R × / IQR | cgroup R/P × (IQR) | Auto (preserva) | Ciência |
|---|---|---|---:|---:|---|---|
| box:uniform-1d | P→P; R→H | U | 1,734 / 0,165 | NE | H síntese histórica; replay P | paired_pass |
| box:uniform-2d | P→P; R→H | U | 2,644 / 0,054 | NE | H síntese histórica; replay P | paired_pass |
| box:uniform-3d | P→P; R→H | U | 3,715 / 0,103 | NE | H síntese histórica; replay P | paired_pass |
| box:uniform-4d | P→P; R→H | U | 4,72 / 0,209 | NE | H síntese histórica; replay P | paired_pass |
| box:uniform-5d | P→P; R→H | U | 5,026 / 0,06 | NE | H síntese histórica; replay P | paired_pass |
| box:adaptive-local-2d | P→P; R→H | A | 2,047 / 0,132 | NE | H síntese histórica; replay P | paired_pass |
| box:adaptive-tensor-1d | P→P; R→H | A | 2,41 / 0,031 | NE | H síntese histórica; replay P | paired_pass |
| box:adaptive-tensor-3d | P→P; R→H | A | 3,72 / 0,078 | NE | H síntese histórica; replay P | paired_pass |
| box:6d-gpi | P→P; R→H | G | 1,578 / 0,033 | NE | P histórico | paired_pass |
| box:6d-direct_gpi | P→P; R→H | D | 4,206 / 0,033 | NE | P histórico | paired_pass |
| box:6d-harmonic_vi | P→P; R→H | V | 2,49 / 0,236 | NE | H síntese histórica; replay P | paired_pass |
| box:12d-gpi | P→P; R→H | G | 3,065 / 0,077 | NE | P histórico | paired_pass |
| box:12d-direct_gpi | P→P; R→H | D | 16,555 / 0,114 | NE | P histórico | paired_pass |
| box:12d-harmonic_vi | P→P; R→H | V | 7,045 / 0,528 | NE | H síntese histórica; replay P | paired_pass |
| box:20d-gpi | P→P; R→H | G | 3,287 / 0,1 | NE | P histórico | paired_pass |
| box:20d-direct_gpi | P→P; R→H | D | 15,449 / 0,877 | NE | P histórico | paired_pass |
| box:20d-harmonic_vi | P→P; R→H | V | 13,744 / 0,675 | NE | H síntese histórica; replay P | paired_pass |
| box:6d-gpi-gn | P→P; R→H | G | 1,836 / 0,027 | NE | P histórico | paired_pass |
| box:6d-harmonic_vi-gn | P→P; R→H | V | 2,828 / 0,162 | NE | H síntese histórica; replay P | paired_pass |
| box:12d-gpi-gn | P→P; R→H | G | 4,178 / 0,067 | NE | P histórico | paired_pass |
| box:12d-harmonic_vi-gn | P→P; R→H | V | 7,427 / 0,073 | NE | H síntese histórica; replay P | paired_pass |
| box:20d-gpi-gn | P→P; R→H | G | 4,804 / 0,128 | NE | P histórico | paired_pass |
| box:20d-harmonic_vi-gn | P→P; R→H | V | 13,319 / 0,178 | NE | H síntese histórica; replay P | paired_pass |
| box:12d-new-quadratic-vi-gn | P→P; R→H | V | 4,568 / 0,033 | NE | H síntese histórica; replay P | paired_pass |
| point:uniform-1d | P→P; R→H | U | 0,82392 / 0,037428 | NE | P histórico, quando suportado | paired_pass |
| point:adaptive-local-2d | P→P; R→H | A | 0,97465 / 0,006719 | 1,005628 (0,001736) | P histórico, quando suportado | paired_pass |
| point:vi-gn-off | P→P; R→H | V | 7,714783 / 0,341895 | 1,003575957 (0,010630293) | P histórico, quando suportado | paired_pass |
| point:vi-gn-on | P→P; R→H | V | 1,731416 / 0,009763 | 1,001757725 (0,002913886) | P histórico, quando suportado | paired_pass |
| point:refit-rb | P→P; R→H | F | 1,697685 / 0,01422 | ND | P histórico, quando suportado | paired_pass |
| point:gpi-gn-off | P→P; R→H | G | 1,01468 / 0,009153 | NE | P histórico, quando suportado | paired_pass |
| point:gpi-gn-on | P→P; R→H | G | 0,972875 / 0,010602 | NE | P histórico, quando suportado | paired_pass |
| point:direct-b1 | P→P; R→H | D | 1,54261 / 0,004419 | ND | P histórico, quando suportado | paired_pass |
| point:direct-b5 | P→P; R→H | D | 3,037295 / 0,012722 | ND | P histórico, quando suportado | paired_pass |
| vant:gn-off | P→P; R→H | V | 3,76805 / 0,092267 | NE | H treino histórico; replay P | paired_pass |
| vant:gn-on | P→P; R→H | V | 3,80074 / 0,02501 | NE | H treino histórico; replay P | paired_pass |
| ring:test_offline_fixed_roster | Offline; N/A | — | NE | NE | P histórico, quando suportado | offline_roster_pass |
| ring:[12d4-direct_gpi-quadratic-quadratic] | P→P; R→H | R | NE | NE | P histórico, quando suportado | functional_pass |
| ring:[12d4-direct_gpi-quadratic-zero] | P→P; R→H | R | NE | NE | P histórico, quando suportado | functional_pass |
| ring:[12d4-direct_gpi-unit-zero] | P→P; R→H | R | NE | NE | P histórico, quando suportado | functional_pass |
| ring:[12d4-gpi-quadratic-quadratic] | P→P; R→H | R | NE | NE | P histórico, quando suportado | functional_pass |
| ring:[12d4-gpi-quadratic-zero] | P→P; R→H | R | NE | NE | P histórico, quando suportado | functional_pass |
| ring:[12d4-gpi-unit-zero] | P→P; R→H | R | NE | NE | P histórico, quando suportado | functional_pass |
| ring:[12d4-harmonic_vi-quadratic-quadratic] | P→P; R→H | R | NE | NE | P histórico, quando suportado | functional_pass |
| ring:[12d4-harmonic_vi-quadratic-zero] | P→P; R→H | R | NE | NE | P histórico, quando suportado | functional_pass |
| ring:[12d4-harmonic_vi-unit-zero] | P→P; R→H | R | NE | NE | P histórico, quando suportado | functional_pass |
| ring:[20d4-direct_gpi-quadratic-quadratic] | P→P; R→H | R | NE | NE | P histórico, quando suportado | functional_pass |
| ring:[20d4-direct_gpi-quadratic-zero] | P→P; R→H | R | NE | NE | P histórico, quando suportado | functional_pass |
| ring:[20d4-direct_gpi-unit-zero] | P→P; R→H | R | NE | NE | P histórico, quando suportado | functional_pass |
| ring:[20d4-gpi-quadratic-quadratic] | P→P; R→H | R | NE | NE | P histórico, quando suportado | functional_pass |
| ring:[20d4-gpi-quadratic-zero] | P→P; R→H | R | NE | NE | P histórico, quando suportado | functional_pass |
| ring:[20d4-gpi-unit-zero] | P→P; R→H | R | NE | NE | P histórico, quando suportado | functional_pass |
| ring:[20d4-harmonic_vi-quadratic-quadratic] | P→P; R→H | R | NE | NE | P histórico, quando suportado | retest_pass |
| ring:[20d4-harmonic_vi-quadratic-zero] | P→P; R→H | R | NE | NE | P histórico, quando suportado | retest_pass |
| ring:[20d4-harmonic_vi-unit-zero] | P→P; R→H | R | NE | NE | P histórico, quando suportado | retest_pass |
| ring:refit[12d4-harmonic_vi-quadratic-quadratic] | P→P; R→H | R | NE | NE | P histórico, quando suportado | functional_pass |
| ring:refit[20d4-harmonic_vi-quadratic-quadratic] | P→P; R→H | R | NE | NE | P histórico, quando suportado | retest_pass |
| ring:recusa[20d8-direct_gpi-quadratic-quadratic] | Recusa tipada; sem execução | — | NE | NE | P histórico, quando suportado | typed_refusal |
| ring:recusa[20d8-direct_gpi-quadratic-zero] | Recusa tipada; sem execução | — | NE | NE | P histórico, quando suportado | typed_refusal |
| ring:recusa[20d8-direct_gpi-unit-zero] | Recusa tipada; sem execução | — | NE | NE | P histórico, quando suportado | typed_refusal |
| ring:recusa[20d8-harmonic_vi-quadratic-quadratic] | Recusa tipada; sem execução | — | NE | NE | P histórico, quando suportado | typed_refusal |
| ring:recusa[20d8-harmonic_vi-quadratic-zero] | Recusa tipada; sem execução | — | NE | NE | P histórico, quando suportado | typed_refusal |
| ring:recusa[20d8-harmonic_vi-unit-zero] | Recusa tipada; sem execução | — | NE | NE | P histórico, quando suportado | typed_refusal |


### Fronteiras e resultados
- BOX corrigido [51142215672](https://github.com/kozttah/ControlLab_Web/actions/runs/51142215672), [fonte](FASE_13_COV15_BOX_CORRIGIDO.md): 120/120 pares, 5 por perfil, 24/24 medianas >1,5×; 16 ≥3×, 4 ≥10×. 117/120 pares >1,5×; uniform-2d, adaptive-local-2d, 6d-gpi tiveram um par abaixo. Ganho da soma solve/treino e diagnóstico separado quando aplicável, não kernel isolado. Os 105/120 da série anterior reprovada (três adaptativas) não foram incorporados. BOX adaptativas limitadas a dois refinamentos admitiram última política válida parcial, sem declarar tolerância atingida. Preservar histórico BASE18+GN6 separado.
- POINT Current9 V6 [51225621957](https://github.com/kozttah/ControlLab_Web/actions/runs/51225621957), [fonte](FASE_13_COV15_POINT_FINAL.md): 45/45 pares quentes, 29/45 vitórias Rust, 25/45 >1,5×; cinco medianas >1,5×, duas ≥3×, nenhuma ≥10×. RPC primária: VI crítico somente, refit RB somente ator, precursor/freeze/rollout independente fora, diagnóstico embutido em GPI/direta. Não extrapolar fator para treino completo. Funcional anterior nove perfis/23 RPCs.
- VANT corrigido [51165464167](https://github.com/kozttah/ControlLab_Web/actions/runs/51165464167), [fonte](FASE_13_COV15_VANT_CORRIGIDO.md): perfil histórico BOX 6D, 1.536/96, 40 atualizações, 80+100 épocas ator, H16; 10/10 pares válidos, diagnóstico embutido 4/4 chegada e permanência em todos os braços. GN-off 231,197s→62,010s; GN-on 249,620s→65,418s (medianas por motor, distintas da mediana pareada). Preparo e replay separado excluídos. Série histórica 3,273799×/3,398741× não agregada; a primeira tentativa corrigida 0/10 foi reprovada pelo comparador DTO de ator provisório, preservada como tal. Frio completo tentativa 51316128226 falhou no primeiro Python antes do treino: 0 pares válidos; causa exata não demonstrada. ND.
- Ring: 27 casos: 1 offline, 16 suportados históricos e 6 recusas (23/27 aprovados inicialmente), quatro 20D4 VI retestadas cientificamente com deadline externo simétrico 900s para ambos, mesma carga, 4/4 e 18 RPCs; 20 suportados totais por recortes, não nova campanha temporal. Não extrapolar para POINT 20D8, que recusou tipadamente. [Relatório](FASE_13_COV15_POINT_FINAL.md). Tempos/memória não ensaiados.

### Recursos/cold: dados complementares, não equivalência
| Perfil POINT | Experimento | Pico P/R (MiB, mediana) | Razão R/P mediana / IQR |
|---|---|---:|---:|
| adaptativa local2D | Cgroup agregado quente | 1044,594 / 1051,055 | 1,005628 / 0,001736 |
| VI GN-off | Cgroup agregado quente | 1047,770 / 1057,391 | 1,003576 / 0,010630 |
| VI GN-on | Cgroup agregado quente | 1047,180 / 1049,680 | 1,001758 / 0,002914 |
| VI GN-off | Processo frio, cgroup agregado | 1042,9766 / 1045,3633 | 1,001960 / 0,004238 |
| VI GN-on | Processo frio, cgroup agregado | 1044,3594 / 1059,5586 | 1,011165 / 0,014974 |

[Adaptativo](FASE_13_CGROUP_ADAPTATIVE_POINT.md), [sem malha](FASE_13_CGROUP_MESHLESS_POINT.md), [frio VI](FASE_13_POINT_VI_COLD_CHARGE.md). Cinco pares por configuração em cada ensaio, lifetime da folha exclusiva inclui harness, navegador, driver, servidor, worker, startup/teardown; cache SO não controlado; não pico de kernel ou RPC. Refit RB/direta B1/B5 cgroup ND (falhou validação primeiro par sem diagnóstico causal exato). No frio VI POINT, GN-off primeira RPC 3,251692× (IQR .061283), setup+RPC 1,351291× (.030639); GN-on primeira RPC 1,465517× (.156138), setup+RPC 1,135529× (.088557). 10/10 pares; não trunca custo de setup para qualificar fluxo completo. As medidas RSS/PSS originais falharam por observador, sem amostra válida. Cgroup é complemento autorizado **prospectivo**, não prova retroativa daquele campo.
 
## 3. Otimizações: disposição científica, sem êxitos fictícios

- GN GPI: MAX02–05 híbrido aceito, preserva solver/decisões host. MAX05 série incremental distinta (B Python/B Rust BOX 6/12/20D GN-off 1,6417/3,6998/3,8113×, on 1,7937/4,5080/5,2005×; POINT zero/quadrático on .7506/.8533×). Porte integral MAX06/07 não demonstra equivalência: solve alterou admissibilidade e exp variou ULP. Host J/exp otimizado não trouxe ganho detectável CPython, 0,98782× total, 0,99424× driver. Não é prova de impossibilidade universal; não repetir sem hipótese nova e testemunha de decisão equivalente. [GN](FASE_13_MAX06_GN_DECISAO.md), [MAX05](FASE_13_MAX05_GPI_GN_WORKER.md).
- MAX06A: compactação anterior Rust/Rust deu 1,574× e 1,583× no treino / 1,454× e 1,468× incluindo replay; não é Python/Rust. Gate frio/recursos literal não cumprido. Não substituir MAX06. [Quente](FASE_13_MAX06A_COMPACT_WORKER_WARM.md), [frio pareado](FASE_13_MAX06A_COLD_PAREADO.md).
- Residência MAX08A/B/D aceites parciais; MAX08C V3 11/13 Worker falhas, dois negativos favoráveis, 0 pares A/B completos. Experimento OFF; sem prova de ganho ponta a ponta. [Disposição](FASE_13_MAX08C_DISPOSICAO.md). Não concluir que residência geral é impossível.
- Cache adaptativo: transporte 1,092× (IQR .298, duas perdas) e reúso combinado .786× (cinco perdas). Sem qualificação cold/memória; não ativar. [Auditoria R2](FASE_13_ADAPTIVE_R2_WARM_AUDIT.md). 
- SIMD: .978× total, .987× ator, duas vitórias em cinco por janela; não ativar. [Piloto](FASE_13_MAX15_SIMD_WORKER_PILOTO.md). Esses pilotos sustentam retorno decrescente no recorte testado. Paralelismo/novas especializações não validados não podem ser chamados ganhos nem impossíveis.
- Preservar perdas e composição já aceitas MAX11A–L/JOINT/ADAPT; no GPI convencional manter formulação existente (sem generalização de perdas), sem novos tangentes WebGPU/SDP.

## 4. Bloqueios e fila real

**COV15 elegível por dependências, não aceito.** Gate literal em PROJECT_STATE: `python scripts/project_governance.py && python -m pytest -q tests/oracles/test_rust_cov_base.py tests/wasm/test_rust_cov_worker.py tests/e2e/test_rust_cov_ui.py tests/performance/test_rust_cov_profiles.py`. [Diretiva COV](../architecture/FASE_13_COBERTURA_RUST.md) exige pares quentes, partida fria, tempos por etapa/cópias/memória, paridade e cobertura do método principal+terminal, fallback/guardas e relatórios com meta mínima histórica 3×, objetivo 10×. Não confundir critério prospectivo estrito >1,5× por célula com cumprimento retrospectivo. A matriz corrigida e recibos funcionais são provas significativas, mas perfis abaixo de 3×, RSS/PSS/cold incompletos (VANT ND), ausência de qualificação por hardware/runtime e critérios finais ainda não satisfeitos não autorizam escolha do aceitador; até executar e auditar gate literal final, registrar pendente, não afirmar aprovação/reprovação daquele gate global apenas com resultados parciais. CI padrão do adaptativo e CI/Pages/smoke do MAX19A passaram; isso não satisfaz o gate global COV15. MAX20A depende COV15 expressamente; MAX20 original também. Sem liberação MOB.

| WP ainda PENDING (prefixo WP-P13-) | Dependências formais |
|---|---|
| COV-15-F9-CLOSE | COV-14-F8-UI, COV15-JOINT-04-F9-REVIEW, COV15-ADAPT-02-F9-WORKER |
| MAX-06-F6-TRACE | MAX-05-F9-GPI-GN-GATE |
| MAX-07-F7-TRACE | MAX-06-F6-TRACE |
| MAX-08-F6-RESIDENT | MAX-07-F7-TRACE |
| MAX-09-F7-RESIDENT | MAX-08-F6-RESIDENT |
| MAX-10-F1-RESIDENT | MAX-09-F7-RESIDENT |
| MAX-11-F6-POINT-LOSS | MAX-10-F1-RESIDENT, POINT-VI-REFIT-RB, POINT-GPI-DIRECT |
| MAX-12-F7-POINT-LOSS | MAX-11-F6-POINT-LOSS |
| MAX-13-F6-ADAPT-REUSE | MAX-07-F7-TRACE |
| MAX-14-F7-ADAPT-REUSE | MAX-13-F6-ADAPT-REUSE, MAX-10-F1-RESIDENT |
| MAX-15-F6-SPECIALIZE | MAX-12-F7-POINT-LOSS, MAX-14-F7-ADAPT-REUSE |
| MAX-16-F7-SPECIALIZE | MAX-15-F6-SPECIALIZE |
| MAX-17-F9-MATRIX | MAX-05-F9-GPI-GN-GATE, MAX-12-F7-POINT-LOSS, MAX-14-F7-ADAPT-REUSE, MAX-16-F7-SPECIALIZE |
| MAX-18-F1-AUTO-DECISION | MAX-17-F9-MATRIX |
| MAX-19-F8-UI | MAX-18-F1-AUTO-DECISION |
| MAX-20-F9-CLOSE | MAX-17-F9-MATRIX, MAX-19-F8-UI, COV-15-F9-CLOSE, MAX-11D-F9-POINT-C-GATE, MAX-11L-F9-POINT-E |
| MAX-06A-F6-GPI-LQR-META | MAX-05-F9-GPI-GN-GATE |
| MOB-01-F7-LIGHT-WORKER | MAX-20-F9-CLOSE |
| MOB-02-F6-F32-NET | MAX-20-F9-CLOSE |
| MOB-03-F1-MOB-CONTRACT | MOB-01-F7-LIGHT-WORKER, MOB-02-F6-F32-NET |
| MOB-04-F8-MOB-UI | MOB-03-F1-MOB-CONTRACT |
| MOB-05-F9-MOB-GATE | MOB-04-F8-MOB-UI |
| MAX-08C-F9-ACTOR-RESIDENT-GATE | MAX-08B-F7-ACTOR-RESIDENT, MAX-11L-F9-POINT-E, MAX-08D-F6-EXCEPTION-CLEANUP |
| MAX-20A-F9-HYBRID-REPORT | MAX-17A-F9-HYBRID-MATRIX, MAX-19A-F8-HYBRID-UI, COV-15-F9-CLOSE, MAX-11D-F9-POINT-C-GATE, MAX-11L-F9-POINT-E, COV15-JOINT-04-F9-REVIEW, COV15-ADAPT-02-F9-WORKER |

Quatro endpoints elegíveis por dependências, mas não aceitos, são COV15, MAX06, MAX06A e MAX08C; restantes têm predecessores pendentes. A disposição científica recomenda não reabrir automaticamente os três experimentos sem nova hipótese. Nenhum status foi alterado por este relatório; os pendentes não devem ser considerados “reprovados” administrativamente sem decisão formal.

## 5. Decisão sugerida ao coordenador

Entregar/publicar este **relatório intermediário factual**, preservando 365 aceites, os 24 pendentes, histórico e stable; encerrar o ciclo experimental híbrido como campanha de resultados, não a Fase 13 nem MAX20A. A publicação do MAX19A está verificada; preservar os registros de publicação e os bloqueios técnicos ainda existentes. Para uma decisão administrativa de sair da fase ou simplificar sua trilha, solicitar autorização expressa distinta: se o coordenador quiser MAX20A formalmente concluído apesar de COV15, elaborar adendo normativo específico que declare a exceção/alteração da dependência e quais evidências faltam, com parecer independente, sem marcar COV15/MAX20 originais aceitos ficticiamente e sem liberar MOB. Não promover Auto indiscriminadamente. Alternativamente manter gates atuais e retomar somente os recortes que faltam quando existir uma hipótese técnica testável e recurso/tempo justificáveis. A decisão atual (métrica agregada e trilha aditiva) não autoriza essa exceção.

**Recomendação F9:** manter solução híbrida funcional comprovada, transparência do painel e Auto histórico; não otimizar por otimismo. Ganhos fortes em VI/direta BOX/VANT coexistem com POINT convencional e malhas pontuais sem ganho, custos de startup e evidências incompletas. Os resultados justificam a abordagem híbrida, mas não uma migração plena ou garantia universal.
