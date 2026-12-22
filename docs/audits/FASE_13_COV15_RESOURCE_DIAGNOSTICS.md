# COV15 — diagnóstico de recursos em Worker real (22/12/2026 UTC)

Parecer independente F9: cinco pares alternados por série, perfil congelado adaptativo local 2D (caixa). As 15 comparações científicas passaram em reprodução independente de first_difference, incluindo proveniência; os 30 braços retornaram código zero e sem falhas de execução. Não houve promoção do Automático nem encerramento COV15.

## Proveniência

| Série | Run / job / artefato | SHA fonte | SHA256 ZIP | Estado |
|---|---|---|---|---|
| memory_sequential | [run 50964673270](https://github.com/kozttah/ControlLab_Web/actions/runs/50964673270/job/157335287812) / 157335287812 / 17508535540 | 20fffecef601b25ea362ffa5759d23d9870d635b | a5c7556e566c87093e7f7dbc1478b7f132309f8bc4b749225620e9ceacba6f73 | failed_or_incomplete |
| cold | [run 50965392344](https://github.com/kozttah/ControlLab_Web/actions/runs/50965392344/job/157337683472) / 157337683472 / 17507528921 | 20fffecef601b25ea362ffa5759d23d9870d635b | 8b23be4bf0aa4d88b14ba42b40486eb3bb7f961c0ff13527df0e1dc033ba34be | diagnostic_complete |
| memory_parallel | [run 50965754491](https://github.com/kozttah/ControlLab_Web/actions/runs/50965754491/job/157338869077) / 157338869077 / 17508388677 | 4ff7cd5dd37688f821935e431ec34b478b50222b | ff4a9827d1e8deafe7d9b5105441e21ad91a95453f2f27d88db377b186bf5a6b | failed_or_incomplete |

Manifesto e WASM iguais nas três séries: c6129d6e5ce6552c3366e0c7f55878dedb121d5f763086cb8785e5f688143019 e e14ac9a5e92bd35c1765c6b2aada70d9052bcd2cebf26e06f3561568f2acb76d. Chromium 151.0.7922.34, viewport 1100×800; Linux hospedado. ZIPs baixados pelo conector GitHub e hashes conferidos; resumo JSON contém somente campos diagnósticos, sem pesos, identificadores de processos, DTO ou caminhos privados.

## Partida fria (separada da memória)

Cada braço em novo supervisor, navegador/contexto e origem localhost, sem aquecimento, HTTP no-store. Cache de páginas do SO não controlado; IDs individuais de origem não foram gravados. O relógio do pipeline inclui verificação Git/manifesto, inicialização do servidor/navegador/Worker e RPC, não teardown.

| Par | Ordem | Pipeline Python (s) | Rust (s) | Razão | RPC Python (s) | Rust (s) | Razão RPC |
|---:|---|---:|---:|---:|---:|---:|---:|
| 1 | P/R | 7.571468 | 6.545668 | 1.156714 | 0.680701 | 0.615924 | 1.105170 |
| 2 | R/P | 6.189264 | 6.308771 | 0.981057 | 0.619233 | 0.631625 | 0.980381 |
| 3 | P/R | 6.266991 | 6.266037 | 1.000152 | 0.639685 | 0.592336 | 1.079936 |
| 4 | R/P | 6.381403 | 6.256192 | 1.020014 | 0.646921 | 0.575278 | 1.124536 |
| 5 | P/R | 6.369435 | 6.212713 | 1.025226 | 0.631437 | 0.572757 | 1.102452 |

Pipeline: mediana 1.020014×, IQR 0.025074, mínimo 0.981057, máximo 1.156714; 4/5 vitórias Rust.

RPC: mediana 1.102452×, IQR 0.025234, mínimo 0.980381, máximo 1.124536; 4/5 vitórias Rust.

A inicialização do Worker ficou entre 5,06 e 5,35 s. Nesta carga, ganhos modestos do RPC são diluídos pela partida. Não comparar diretamente com série aquecida.

## Memória (coletor sequencial e repetição paralela)

RSS/PSS em KiB: somas amostradas dos processos Chromium com identidade e ancestralidade observadas. RSS pode contabilizar páginas compartilhadas mais de uma vez. Não são medidas de pico contínuo nem memória WASM isolada. Critério mantido: alvo 25 ms, intervalo entre inícios ≤50 ms, duração de cada snapshot ≤25 ms, baseline válido e nenhuma amostra inválida dentro da janela RPC.

| Série | Amostras válidas / tentadas dentro do RPC | Mediana da duração dos snapshots (ms) | IQR (ms) | Faixa (ms) | Braços sampled | Pares completos |
|---|---:|---:|---:|---:|---:|---:|
| memory_sequential | 182/182 | 35.511 | 3.582 | 32.245–57.821 | 0/10 | 0/5 |
| memory_parallel | 236/236 | 13.758 | 3.342 | 10.355–51.315 | 5/10 | 2/5 |

Todos os baselines válidos; zero erro de leitura dentro da janela RPC. No sequencial, 10/10 braços partial_ND por duração e gap; na repetição de quatro leituras concorrentes, 5/10 partial_ND por duração (25,39–51,32 ms), com um também acima do gap permitido (67,31 ms). As duas séries são jobs hospedados diferentes, não comparação pareada da implementação do coletor. Não inferir speedup computacional do solver a partir desses tempos.

| Fase do coletor paralelo | n | Mediana (ms) | IQR (ms) | Máximo (ms) |
|---|---:|---:|---:|---:|
| Árvore de processos anterior | 236 | 3.798 | 1.423 | 32.968 |
| Leituras em paralelo (parede) | 236 | 6.114 | 2.442 | 15.026 |
| Árvore posterior/validação | 236 | 3.678 | 1.453 | 8.873 |
| Leitura individual | 1416 | 0.775 | 0.987 | 11.692 |

A cauda do levantamento anterior de processos (até 32,968 ms) evidencia por que paralelizar smaps não basta para cumprir todos os limites de cadência. O coletor também pode disputar CPU com o navegador.

| Série / motor | Baseline PSS | Baseline RSS | Máximo PSS observado | Máximo RSS observado |
|---|---:|---:|---:|---:|
| memory_sequential / python | 905512 | 1214804 | 951620 | 1259492 |
| memory_sequential / rust_wasm | 905044 | 1209896 | 950721 | 1255104 |
| memory_parallel / python | 904925 | 1212532 | 949204 | 1255984 |
| memory_parallel / rust_wasm | 905512 | 1212292 | 953296 | 1261492 |

Valores acima são medianas dos cinco braços por motor; não usar como picos, deltas certificados ou prova de diferença de memória. O JSON preserva os deltas somente nos braços que passaram cobertura.

## Isolamento e decisão

Cada série observou 60 identidades Chromium distintas (PID/starttime), sem interseção entre braços e sem sobreviventes conhecidos. Houve lacunas durante observação de processos fora dos RPCs em ambas as séries de memória e na partida fria; a árvore não atesta ausência de processos nunca observados ou reparentados. Nenhum PID é divulgado no resumo.

**Conclusão:** a partida fria deste perfil está medida como diagnóstico; o requisito integral de memória permanece ND. A repetição limitada obteve cinco braços sampled (dois pares completos), insuficientes para qualificação. Registrar a limitação de cadência observada, não reduzir os critérios, nem repetir indefinidamente sem nova estratégia comprovada. Nenhuma promoção do Automático, certificação de pico, extrapolação para outros perfis/dispositivos ou fechamento COV15.

Resumo numérico: docs/audits/evidence/FASE_13_COV15_RESOURCE_DIAGNOSTICS.json.
