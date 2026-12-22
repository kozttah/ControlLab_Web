# MAX06A — candidato compacto: diagnóstico quente em Worker real

**Disposição F9: evidência diagnóstica quente verificada; MAX06A permanece bloqueado para aceite integral.** Não altera produto, Automático, estado do WorkPackage ou aceites anteriores.

## Proveniência reproduzível

Execução manual [50964513524](https://github.com/kozttah/ControlLab_Web/actions/runs/50964513524), job [157334759233](https://github.com/kozttah/ControlLab_Web/actions/runs/50964513524/job/157334759233), concluído com sucesso. Chromium 151.0.7922.34 em Linux x86-64 (Azure). O [JSON sanitizado](evidence/FASE_13_MAX06A_COMPACT_WORKER_WARM.json) contém todos os pares, hashes e contadores, sem pesos, trajetórias ou logs brutos.

| Braço | Fonte | Árvore | SHA-256 manifesto |
|---|---|---|---|
| A | `20fffecef601b25ea362ffa5759d23d9870d635b` | `ece04115327e700a7fbbed44c4f04dcdfe1dc475` | `c6129d6e5ce6552c3366e0c7f55878dedb121d5f763086cb8785e5f688143019` |
| B | `50fb0b42b3b6b8ac3adc5b8eb7b722ac4d398888` | `273a96af6ec032148ebf038101114b99a7c36e14` | `322182d7ae49dbccfaffe319b8f398b8fb1d1cc1abd6d3c4daa975aaa9fcb63b` |

O candidato B foi construído em commit local isolado, filho de A, com os quatro arquivos do [patch exato](evidence/MAX06A_COMPACT_DIAGNOSTIC/candidate.patch) já revisado em CPU. SHA-256 do patch: `22fe3ececa2498218a9436204d8fc67c10f5c1bf676b2c432e69758090254d53`. O produtor verificou os quatro pós-estados, as árvores limpas, os 48 ativos de cada manifesto, a igualdade de Wasm e bundle principal. Ambos usam o Wasm stock `e14ac9a5e92bd35c1765c6b2aada70d9052bcd2cebf26e06f3561568f2acb76d`. Diferem somente wheel, SBOM e service worker; a otimização é de reúso de metadados, não portabilidade integral do GN nem novo código Wasm.

O ZIP do [artefato de diagnóstico](https://github.com/kozttah/ControlLab_Web/actions/runs/50964513524/artifacts/17507398023) tem 307.497 bytes e SHA-256 `1fd08228a96ff954d4bcf3015bb5a49af3554998e5a7757eb041d3820c3026b9`, verificado por download independente. Os dois hashes internos de `raw/SHA256SUMS` conferiram (preservados no JSON sanitizado). O artefato original tem retenção de 14 dias; o resumo mantém as métricas reproduzíveis sem divulgar o bruto. A referência histórica é o [relatório MAX06A](FASE_13_MAX06A_GPI_LQR_METADATA.md); não se misturam as duas séries.

## Desenho experimental e resultados

Dois perfis pontuais com LQR terminal, GPI convencional, GN ligado e ator explícito, mesmos DTOs e sementes nos dois braços. Uma referência Python em cada build, aquecimento em cada braço, cinco pares alternados AB/BA/AB/BA/AB de Rust solicitado (execução efetiva híbrida), no Worker real, contextos separados do mesmo processo Chromium. O cronômetro é o da RPC de treinamento, incluindo diagnóstico inline obrigatório, mas excluindo boot e replay separado. A razão é A/B, não Python/Rust. O IQR é Q3−Q1 com quantis inclusivos; a mediana com replay é a mediana dos cinco quocientes `(treino_A+replay_A)/(treino_B+replay_B)`.

| Perfil | Mediana A/B | IQR | Mínimo | Mediana com replay |
|---|---:|---:|---:|---:|
| point-zero-gn-1 | 1.574393 | 0.023687 | 1.538614 | 1.454419 |
| point-quadratic-gn-1 | 1.583471 | 0.010883 | 1.566461 | 1.467980 |

Os dez quocientes de treinamento são superiores a 1,5; cada perfil satisfaz o critério incremental quente preexistente (todos >1 e mediana−1 > IQR). O replay separado praticamente não muda e a mediana da janela treino+replay é inferior a 1,5 nos dois perfis. Não se mede tempo total desde partida fria, ganho contra Python ou desempenho global da bancada.

| Perfil | Par | Ordem | Treino A (s) | Treino B (s) | Replay A (s) | Replay B (s) | A/B treino |
|---|---:|---|---:|---:|---:|---:|---:|
| point-zero-gn-1 | 1 | AB | 1.491187 | 0.969176 | 0.234231 | 0.236578 | 1.538614 |
| point-zero-gn-1 | 2 | BA | 1.457448 | 0.925721 | 0.232704 | 0.242697 | 1.574393 |
| point-zero-gn-1 | 3 | AB | 1.475854 | 0.923927 | 0.246949 | 0.235959 | 1.597371 |
| point-zero-gn-1 | 4 | BA | 1.446490 | 0.919174 | 0.234359 | 0.236510 | 1.573684 |
| point-zero-gn-1 | 5 | AB | 1.458182 | 0.899662 | 0.234487 | 0.240880 | 1.620810 |
| point-quadratic-gn-1 | 1 | AB | 1.623275 | 1.025137 | 0.241443 | 0.245125 | 1.583471 |
| point-quadratic-gn-1 | 2 | BA | 1.578820 | 0.997324 | 0.239108 | 0.245578 | 1.583056 |
| point-quadratic-gn-1 | 3 | AB | 1.543278 | 0.985201 | 0.252257 | 0.243298 | 1.566461 |
| point-quadratic-gn-1 | 4 | BA | 1.555302 | 0.975760 | 0.239085 | 0.238879 | 1.593939 |
| point-quadratic-gn-1 | 5 | AB | 1.614292 | 0.988225 | 0.280994 | 0.270718 | 1.633526 |

O JSON conserva a precisão original de todos os tempos, razões e agregações.

## Paridade e atribuição

| Perfil | LQR linhas A→B | LQR lotes A→B | RK4 GN linhas A=B | RK4 GN lotes A=B | Hits B |
|---|---:|---:|---:|---:|---:|
| point-zero-gn-1 | 5359→3741 | 2492→874 | 923 | 68 | 2130 |
| point-quadratic-gn-1 | 5297→3695 | 2450→848 | 860 | 35 | 2126 |

Cada linha desta tabela foi invariável nos cinco pares do respectivo perfil. Comparação independente dos brutos pelo produtor V2: 10/10 pares e ambos os aquecimentos passaram o oráculo Python separado, pesos/histórico/diagnóstico na tolerância de comparação fixada e identidade exata da projeção científica JSON pública A/B. Forward e VJP do ator, propagação física RK4, batching GN e LQR tiveram contadores nativos positivos simultaneamente na etapa GPI. Os demais contadores de trabalho não terminal foram iguais, inclusive rechecks escalares, stencils, candidatos, decisões GN, ajustes do crítico e validações; sem chamada de proposta GN em Rust. Replay explícito teve atribuição nativa própria, e o diagnóstico inline continua host. Hits identificam reúso, não tempo economizado nem trabalho Rust adicional.

O hash científico verifica o JSON após transporte (preserva zero com sinal somente quando o transporte o entrega), não a prova IEEE-754 antes da serialização no navegador nem gradientes intermediários ocultos.

## Como repetir e limites de aceite

A [workflow manual](../../.github/workflows/max06a-compact-worker-pilot.yml), executada no [SHA fonte](https://github.com/kozttah/ControlLab_Web/commit/20fffecef601b25ea362ffa5759d23d9870d635b), constrói A/B, exige os hashes do patch e Wasm, usa versões fixadas e executa o [produtor V2](../../tests/performance/rust_max_gpi_lqr_metadata.py). Em checkout do mesmo SHA, com builds privados previamente preparados, utilizar:

```sh
PYTHONPATH=. CONTROLLAB_CHROMIUM=<chromium> \
  python tests/performance/rust_max_gpi_lqr_metadata.py \
  --baseline-root <A> --baseline-source <SHA-A> \
  --baseline-manifest <SHA256-manifesto-A> \
  --candidate-root <B> --candidate-source <SHA-B> \
  --candidate-manifest <SHA256-manifesto-B> --output <novo-diretorio>
```

O produtor exige B como filho local direto de A, os quatro pós-estados exatos, fontes limpas e manifestos válidos; o candidato não é um commit publicado na main. O fluxo não dispara Pages nem altera o motor padrão.

Os logs do job registraram um `TargetClosedError` durante o encerramento da descoberta isolada do executável Chromium pelo Playwright, antes dos pares; a execução real prosseguiu, o job foi bem-sucedido e o log do produtor estava vazio. Isso não foi falha observada de RPC ou paridade, tampouco comprovação de limpeza completa dos processos.

**Ainda pendentes:** partida fria, RSS/PSS e limpeza de processos, prova científica IEEE-754 pré-serialização, cancelamento e casos negativos reais, corpus normativo e auditoria integral. Nenhum resultado justifica promoção do Automático, aceite de MAX06A ou alegação de ganho do GN inteiro.
