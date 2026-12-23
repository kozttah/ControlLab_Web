# Fase 13 — piloto de carga de memória em cgroup dedicado: malha adaptativa local 2D com LQR terminal

Parecer factual F9, não normativo. O [run 51238679485](https://github.com/kozttah/ControlLab_Web/actions/runs/51238679485), tentativa 1, foi concluído com sucesso. Head de execução `6b54d4a6f7453b23aa8dd3404cf8e0815dcf7196`; workflow `.github/workflows/pointlqr-adaptive-cgroup-charge-pilot.yml`, blob `393f35c5f7cd6f99df0c6e70f4229a10752cc80a`, SHA-256 `8cb61c42f0f57bd912b559b13e65795a1696c5ee268c1887cf2ce03049692ca8` (V2c exato). Fonte científica `8936518743dafa0525017647e3e88e8e3d97c7c4`, árvore `3464f55a8d61c7fabc8c7f1c773ee8f8324a82d0`, manifesto `712680b0ab47127e40e25a6241c4d44e8bcc6414a7816374b238280e6ee14361` com 48 ativos, Chromium 151.0.7922.34, perfil adaptive-local-2d, DTO SHA-256 `0f1d0ae6b52b6d62d43faa359c1164c0e665613525cf07a21c982ef35a00370b`, exatamente o DTO desse perfil na bateria Current9 V6 full45.

Artefato 17623304120, nome `pointlqr-adaptive-cgroup-charge-pilot-51238679485-1`, ZIP de 6.452 bytes, SHA-256 `4af088c514b176f21a7d82b15cf11d4d15a8adfac87319052a61453c2173f7ab` correspondente ao digest do GitHub. Quatro arquivos permitidos, sem extras e CRC íntegro: checkpoint.json (SHA `96bed2004dd7b96f44c1509efa667e3bbb00808761d675670522648710af544b`), success/receipt.json (SHA `d5beda49d4e8f61a953981ef3ed7c8390bfcf12e195dc8c94ba09d2a6bc5a25d`), success/release-manifest.json (manifesto acima) e success/pin.json (SHA `f7b84112787c0ac08bd0547056aa09b3da2c144e111e1fb01855a9685082196f`). O verificador de recibo exato passou novamente com o hash do DTO da bateria full45 e a allowlist de contadores Current9, além de recomputação independente das estatísticas e verificações estruturais.

## Método e evidência

Cinco pares em ordem alternada Python/Rust, Rust/Python, Python/Rust, Rust/Python, Python/Rust. Cada braço tem um cgroup v2 novo, exclusivo, com aquecimento e solução medidos mais replays por token próprio (4 RPCs por braço). O produtor verifica a ciência nas duas etapas, requests exatos, IDs únicos e comparação intermotor de solução e trajetória; 40 RPCs e 5/5 pares com science_passed=true no recibo sanitizado. O relatório não reabre registros privados de RPCs. Nos dez braços: cgroup vazio inicial com current e peak zero; exclusividade e navegador testemunhados; seis marcadores de handshake na ordem exigida; child rc0; vazio natural verificado, remoção concluída, sem limpeza forçada. Cinquenta medições (cinco barreiras por braço): picos não decrescentes, current ≤ peak, eventos low/high/max/oom/oom_kill todos zero, swap zero. A memória residual após vazio natural não é necessariamente zero por conta das cargas de cache.

Cada um dos cinco braços Rust comprovou método principal e avaliação terminal simultâneos: 6 rust_advance_calls, 3 rust_howard_solves, 6.386 rust_terminal_rows em 844 lotes; replay com 12 rust_sim_ok_rows e 13 rust_terminal_rows. Preparação terminal, tabelas de estêncil e componentes de rollout continuam host; Python não recebe crédito Rust. Estes valores são os contadores das operações medidas, não somas da sessão inteira.

A métrica é a cobrança de bytes de todo o cgroup exclusivo, `memory.peak` durante sua vida, sem reinício. Inclui Python do benchmark, servidor, driver, navegador, Worker, inicialização, aquecimento, operação principal, replays, captura e encerramento. Não é heap Wasm, RSS/PSS de processos ou pico isolado do RPC. As leituras de `memory.stat` são assíncronas; anon/file/kernel/shmem não constituem decomposição simultânea do pico. Shmem é subconjunto de file, não deve ser somado a ele. Cache de arquivos pode ser atribuído de modo diferente pelo SO. Supervisor e observador privilegiado mantidos fora do leaf, conforme protocolo V2c revisado.

## Resultados

Pico de cobrança por braço (MiB, onde 1 MiB = 2^20 bytes):

| Par | Ordem | Python | Rust híbrido |
|---|---|---:|---:|
| 1 | P/R | 1.084,316 | 1.060,070 |
| 2 | R/P | 1.043,043 | 1.062,141 |
| 3 | P/R | 1.044,594 | 1.049,434 |
| 4 | R/P | 1.044,402 | 1.051,055 |
| 5 | P/R | 1.044,641 | 1.050,520 |

| Motor | Mediana bytes | IQR bytes | Mediana MiB | IQR MiB | Mín–máx MiB |
|---|---:|---:|---:|---:|---:|
| Python | 1.095.335.936 | 249.856 | 1.044,594 | 0,238 | 1.043,043–1.084,316 |
| Rust híbrido | 1.102.110.720 | 10.014.720 | 1.051,055 | 9,551 | 1.049,434–1.062,141 |

Mediana das razões pareadas Rust/Python 1,005628 (IQR 0,001736), quatro de cinco pares com pico Rust maior. A diferença mediana pareada é aproximadamente +0,563%, descritiva desse único perfil e ambiente. A mediana dos picos de cada motor não substitui a mediana das razões pareadas. IQR calculado como diferença dos valores ordenados de índices 3 e 1 (base zero).

Medianas nas barreiras (MiB, não são picos exclusivos da etapa):

| Motor/etapa | current | anon | file |
|---|---:|---:|---:|
| Python pós-aquecimento | 1.040,262 | 1.008,637 | 12,922 |
| Rust pós-aquecimento | 1.046,906 | 1.015,383 | 12,918 |
| Python pós-primary | 1.043,898 | 1.012,133 | 12,973 |
| Rust pós-primary | 1.045,391 | 1.013,641 | 12,973 |
| Python pós-rollout | 1.044,594 | 1.012,664 | 12,984 |
| Rust pós-rollout | 1.045,254 | 1.013,445 | 12,984 |
| Python vazio natural | 1,289 | 0,000 | 0,082 |
| Rust vazio natural | 0,645 | 0,000 | 0,086 |

O primeiro braço Python, que abre a série, apresentou file de cerca de 52 MiB pós-primary, versus cerca de 13 MiB nos demais; não se atribui causalmente a diferença ao motor. Esse dado evidencia a necessidade de distinguir memória anônima de cache no perfil.

## Disposição F9

PASS do piloto separado de carga agregada de memória: prova limitada a cinco pares da malha adaptativa local 2D pontual, com paridade e composição verificadas. Mostrou diferença pequena na mediana observada da carga total neste piloto, sem teste estatístico de equivalência nem extrapolação a outras dimensões, browser ou dispositivos. RSS/PSS permanece ND, `warm_rpc_peak_only=false`, `timing_evidence=false` e `promotion_evidence=false`. Não resolve a falha anterior do instrumento RSS/PSS, não mede tempo de execução e não determina qualificação de memória ou novo Automático. A bateria full45 continua série temporal separada e esse perfil tinha mediana de ganho abaixo de 1,5×. Nenhum aceite normativo, status, fechamento COV15/MAX ou alteração de branch estável resulta deste parecer.
