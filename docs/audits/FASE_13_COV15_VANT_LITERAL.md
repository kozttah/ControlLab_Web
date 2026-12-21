# Fase 13 — VANT longitudinal completo (repetição prospectiva no Worker)

## Escopo e método

Ensaio de evidência, sem alteração de produto ou aceite de WorkPackage. A galeria sintética de VANT longitudinal 6D foi executada pela interface e pelo Worker real no Chromium 158.0.8127.0, resolução 1366×900, com o produto de referência `772d565a89b91e2937e9ac4e0a292b5c5bd5b9b3`. Um processo Chromium foi usado para toda a série, com página, contexto e Worker novos por braço; service workers bloqueados. Repetiu-se o aquecimento original de 128/8/1 e as duas importações. Não medimos partida fria de processo.

Parâmetros fixos: 1.536 pontos de treino, 96 de validação, 40 atualizações do crítico, 80+100 épocas do ator, horizonte 16 e semente 0, com e sem Gauss–Newton. Foram cinco pares por configuração, com ordem alternada dentro de cada configuração. Não houve repetição, exclusão ou ajuste do trabalho de nenhum braço.

Tempo: treino do crítico mais refit do ator, incluindo diagnóstico automático. Preparação e diagnóstico/replay separado foram verificados, mas não entram no tempo. Razão por par: Python dividido por Rust/WASM. O IQR é a diferença entre o quarto e o segundo valores dos cinco ordenados. Esse recorte não é o agregado de RPCs dos perfis curtos COV15.

## Resultado verificado pela F9

| GN | Pares | Mediana Python (s) | Mediana Rust/WASM (s) | Mediana das razões | IQR | Mín.–máx. |
|---|---:|---:|---:|---:|---:|---:|
| Desligado | 5/5 | 164,556 | 49,588 | 3,273799× | 0,153663 | 3,228846–3,451249× |
| Ligado | 5/5 | 179,616 | 52,542 | 3,398741× | 0,061213 | 3,321935–3,508749× |

Os dois diagnósticos confirmaram chegada e permanência para as quatro partidas em todos os 20 braços. A F9 recomputou os dez pares a partir dos corpos, verificou todos os hashes e os vínculos dos snapshots próprios (`critic → actor → diagnose`) e reconstruiu a paridade de pesos e das trajetórias avaliadas dentro da tolerância do ensaio e conferiu os contadores nativos por etapa. Os hashes foram checados dentro de cada braço, não como critério de igualdade bit a bit entre os motores. Estado interno do Adam, todas as trajetórias de treino e cenários além das quatro partidas não fizeram parte dessa comparação. O motor Python independente foi usado como referência; a rota forçada Rust/WASM executou trabalho nativo e permaneceu híbrida, com orquestração, partes do ajuste e verificações em Python.

Contagens agregadas dos cinco braços Rust, por configuração:

| Etapa nativa | GN desligado | GN ligado |
|---|---:|---:|
| Linhas de VI do crítico | 410.346 | 677.936 |
| Linhas de busca gulosa do crítico | 532 | 532 |
| Propostas GN do crítico | 0 | 532 |
| Propostas GN do professor | 0 | 13 |
| Linhas de VJP da MLP do ator | 1.485.322 | 1.451.204 |
| Linhas nativas de trajetória no ator | 594.521 | 577.462 |
| Linhas de diagnóstico automático | 297 | 325 |
| Linhas do diagnóstico separado | 297 | 325 |

Essas contagens atestam chamadas/linhas da etapa correspondente, não que todo o algoritmo daquela linha migrou para Rust. As duas linhas de diagnóstico são operações separadas. O Worker carregou o binário WASM com HTTP 200 nos braços forçados; não houve ativos negados.

## Rastreabilidade e limitações

- SHA-256 do manifesto de referência: `5925cfaaa7cd2b3bb981785777613c7cdaa9841c1f3d4138155cc0b6938c404d`. A F9 rechecou 48 ativos no disco e identificou 15 efetivamente servidos; o manifesto, fixado pelo hash, não foi requisitado nesse ensaio com service workers bloqueados.
- SHA-256 do resumo original: `38dbd2ce4632f990a88ab610b8a45c6d05b744dbb4f970da285d62b831f5ea6f`. SHA-256 do conjunto ordenado dos 20 hashes dos corpos, separados por LF: `d1d973ab6fb07c00b3837d349dbd1266910117e1e55286ec004a07a9dece3038`. Os corpos não são publicados.
- A meta de engenharia de 3× foi superada neste perfil, nas duas configurações. Este ensaio não cobre LQR terminal pontual, RSS/PSS, partida fria real, dispositivos móveis, decisão do Automático nem o fechamento do COV15. Não é uma nova certificação de desempenho da preview publicada.
