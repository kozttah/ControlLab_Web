# ControlLab Web 2.0 — Pyodide, Xeus e Numba no Chromium

**Decisão recomendada: manter Pyodide como motor do ControlLab Web.** O critério acordado para reconsiderar a troca é ganho de **mais de 3× em cada uma das duas cargas**, no cálculo completo e em casos representativos, sem perder a validação e a portabilidade atuais. O semi-lagrangiano mostrou potencial, mas o SDP ficou muito abaixo do corte.

## Como foi medido

Benchmarks locais na mesma máquina (AMD EPYC 9V74), no Chromium headless 158.0.8127.0; as páginas e os arquivos de entrada foram servidos por HTTP local. Baseline: Pyodide 0.27.5, Python 3.12.7, NumPy 2.0.2 e SciPy 1.14.1, binários fixados pelo projeto. Comparador: [runtime aberto PyMC Labs v0.1.0](https://github.com/pymc-labs/nuts-rs-wasm/releases/tag/v0.1.0), conferido contra os SHA256 da distribuição, com Xeus Python 3.13.1, NumPy 2.4.6, SciPy 1.18.0, Numba 0.66.0 e llvmlite 0.48.0. Esse pacote distribui dependências extras do PyMC; não é uma distribuição mínima proposta para o ControlLab.

A coluna Pyodide/Numba mistura efeito de motor, versões das bibliotecas e aceleração de trechos. A comparação NumPy/Numba dentro do Xeus isola melhor o efeito da compilação. O tempo medido é o da operação Python completa dentro do navegador, não latência de clique até renderização; não inclui boot, importações iniciais ou interface e transporte RPC da aplicação. Não houve troca de motor, deploy nem mudança de código do aplicativo. Os [dados brutos](ControlLab_Web_2.0_Benchmark_Motores_dados.json) registram repetições, resultados e primeira execução.

## SDP: solver atual

Usou o `native_primal_dual` da revisão [`da0d23d`](https://github.com/kozttah/ControlLab_Web/commit/da0d23d198a06d9b51b1cbe0fb08d842c315fe41), incluindo montagem interna da solução, iteração e verificação do certificado, com o problema canônico já construído. Casos: `CTRL_BRL_D2_MIN` do gate 0B e estabilização contínua de plantas diagonais de 16, 24 e 32 estados. Para reproduzir as últimas: `A=diag(-1,-1.1,...,-1-0.1(n-2),0.5)`, `B=e_n`, `alpha=0.2`, `continuous_stabilization_lmi` seguida de `solve(...,backend="native_primal_dual")`. Protótipo Numba só para simetrização (`_sym_into`) e montagem Schur F1 (`_InternalConeBlock.assemble_schur_block`); os demais caminhos, fatorações NumPy/SciPy e o verificador não mudaram. Sete repetições quentes, alternadas entre os dois modos do Xeus.

| Caso | Pyodide | Xeus sem JIT | Xeus + Numba | Pyodide / Xeus+Numba |
| --- | ---: | ---: | ---: | ---: |
| BRL · H∞ mínimo | 63,7 ms | 67,0 ms | 63,0 ms | 1,01× |
| LTI · 16 | 84,0 ms | 75,9 ms | 74,5 ms | 1,13× |
| LTI · 24 | 170,2 ms | 164,3 ms | 154,7 ms | 1,10× |
| LTI · 32 | 344,8 ms | 331,3 ms | 278,8 ms | 1,24× |

O máximo foi **1,24×** frente ao Pyodide (1,19× no mesmo Xeus). Todos retornaram `success` e `validated_dual`. No BRL, a diferença do objetivo entre os modos Xeus foi de aproximadamente 1e−10, e a maior diferença absoluta em uma variável foi 4,23e−6. A primeira chamada BRL com JIT levou **1,94 s**, contra **0,16 s** no Xeus sem JIT, sem contar o carregamento inicial. O teste não cobre todos os caminhos Schur, casos patológicos nem o teto de variáveis suportado.

Um perfil auxiliar em Pyodide/Node, com cinco casos, estimou que tornar instantâneas toda a montagem de Schur e a simetrização daria 1,04–1,12× naquelas execuções. Isso é uma estimativa local, não um limite para outros algoritmos. Boa parte da solução continua em álgebra linear já compilada e demais etapas que o protótipo não altera.

## Semi-lagrangiano: cálculo completo de uma política

Usou um caso sintético acoplado, com duas entradas limitadas, nove ações conjuntas, domínio `[-1,1]^d`, região-alvo central, passo 0,32, grade cartesiana e um único peso CPI de 0,7, ainda com dois campos de custo. É o protótipo de pesquisa da transformação harmônica, não uma bancada já presente no ControlLab, e não é uma busca de Pareto nem uma implementação distinta de Bellman escalar. Até seis iterações externas, 200 varreduras internas e tolerância 1e−8. Cronômetro desde a criação do problema, incluindo transporte/interpolação, atualização e avaliação da política. Cinco repetições quentes por combinação, alternadas no Xeus. O pacote e as políticas do repositório privado não são redistribuídos.

| Malha | Pyodide/NumPy | Xeus/NumPy | Xeus/Numba | Pyodide / Xeus+Numba | Xeus NumPy / Numba |
| --- | ---: | ---: | ---: | ---: | ---: |
| 3D · 2.197 | 0,140 s | 0,134 s | 0,047 s | 2,96× | 2,83× |
| 4D · 14.641 | 1,005 s | 0,934 s | 0,316 s | 3,18× | 2,95× |
| 5D · 16.807 | 2,041 s | 1,948 s | 0,477 s | 4,28× | 4,08× |

Políticas e valores das três malhas com hashes idênticos nos três modos; resíduo final de avaliação entre 5,87e−9 e 8,55e−9. O ganho quente em 5D justifica investigar aceleração localizada. Somente a troca de runtime não reproduz esse ganho: a parte acelerada é a avaliação de política; no caso 5D foram **1,77 s → 0,30 s** dentro do Xeus para a avaliação, e **1,95 s → 0,48 s** para o cálculo completo. A primeira operação 3D com compilação levou **2,71 s**, sem o boot e as importações. Não se mediu ganho em celular nem pico total de RAM.

## Custo de validação e decisão

A prova de conceito isolada foi viável; a migração do produto não é substituição direta de uma chamada. Na versão atual, o [Worker](../../web/worker/pyodide_worker.ts) usa carregador, instalação local, `PyProxy`, conversão de buffers, interrupção e callbacks de progresso próprios do Pyodide. Em Xeus seria preciso adaptar essas interfaces e revalidar RPC e contratos, saídas científicas, cancelamento e recuperação, arquivos e exportações, carga fria, limite de memória, política de conteúdo e cache offline em hospedagem equivalente. O notebook não revalida as sete bancadas. Nesta prova, o pacote Xeus com dependências extras inicializou em aproximadamente 5,7–6,2 s, contra cerca de 2,5–2,6 s de Pyodide + NumPy/SciPy local; não extrapolar essa diferença para um pacote Xeus enxuto nem para uma conexão real.

**Encaminhamento:** não migrar o SDP nem o motor principal. Para o futuro piloto de controle ótimo, começar com o caminho Pyodide validável e considerar um kernel Wasm pré-compilado e carregado sob demanda se o cálculo ficar pesado. Comparar soluções, tempo do primeiro uso e das repetições, memória e cancelamento no Worker real antes de adotar esse kernel. Não manter dois runtimes completos só para acelerar uma bancada.
