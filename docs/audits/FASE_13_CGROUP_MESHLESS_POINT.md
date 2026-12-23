# Fase 13 — carga de memória cgroup dos cinco perfis pontuais sem malha (resultado parcial)

**F9 — 23/12/2026, diagnóstico não normativo.** Run [51248209251](https://github.com/kozttah/ControlLab_Web/actions/runs/51248209251), tentativa 1, head `acff7f55e57fd9d838a5a9883259ceca77099e58`. Cinco jobs, dois success (VI GN-off/on) e três failure (refit R+B, direta B1/B5). **10/25 pares completos e 40 RPCs validadas por recibos; não PASS global.** As três falhas ocorreram na etapa scientific_pair_validation do primeiro par, antes de exportar qualquer medida válida. Não se infere causa exata ou falha do produto a partir da etapa.

## Identidade, integridade e escopo

Workflow `.github/workflows/pointlqr-meshless-cgroup-charge.yml` SHA256 b51297f3fa2252ca592dbe12d749cc0e4abd8ba953347e4456caf4d85e939b3b, blob 3c73737734d195c4a844830e2be373c79f737c54. Fonte `8936518743dafa0525017647e3e88e8e3d97c7c4`, árvore `3464f55a8d61c7fabc8c7f1c773ee8f8324a82d0`, manifesto SHA256 712680b0ab47127e40e25a6241c4d44e8bcc6414a7816374b238280e6ee14361, Chromium 151.0.7922.34. Mesmo produto e DTO da prova Current9 V6.

Foram conferidos todos cinco ZIPs (CRC, membros exatos, SHA256 coincidente com digest GitHub). Sucessos contêm apenas checkpoint.json e success/{release-manifest.json,receipt.json,pin.json}; falhas contêm apenas checkpoint.json. Os dois manifestos e pins conferem; pin SHA256 f7b84112787c0ac08bd0547056aa09b3da2c144e111e1fb01855a9685082196f. Reexecutei `validate_public_receipt` exato (helper ae2cc615..., allowlist aprovada Current9 V6 fonte SHA256 807e651ccf62817cad5a4f7c30a22a8998135d5c5d1e0c4fc447f14553eda169, hash DTO conferido com recibo Full45) independentemente nas duas VI, ambas PASS.

| Perfil | Artefato | Bytes ZIP | SHA256 ZIP | Recibo / checkpoint |
|---|---:|---:|---|---|
| VI GN-off | 17627516246 | 6395 | 457ce2b74429e9e02b108857825141b7324b4df9db769410cd7bd0f21bfb59d1 | receipt 7ad708645bdf75e660eb1993fdfa3fb5ed378685b30bb8ec487dea074cd9f980 |
| VI GN-on | 17628310429 | 6445 | df50cb96c9a727b525655b8e6b4870cdc35466503a565f41ecaa171b79910394 | receipt 5fbde9860440676f10df490a8f940834b05da33fbb968edc560eb58c298e2bae |
| Refit R+B | 17628425541 | 347 | 9f63df53056c755db60300ae4acc3f95131d654e30085bbec2d9d2b3fec158df | checkpoint somente |
| Direta B1 | 17626324482 | 347 | a00dcb4b56ed12c6d93da76cc34572d1b9fc6dfeb5767669de06b28872c0b865 | checkpoint somente |
| Direta B5 | 17628606430 | 347 | 029fe0c73ef680d88bc745b6a7222a8867963f81cf8fa7dad04d936e8f75b466 | checkpoint somente |

## Fenômeno medido e paridade

Cinco pares alternados por VI, cada braço novo leaf cgroup v2 exclusivo, uma operação do crítico no warmup e outra na medição: 20 chamadas por VI, sem rollout separado. Verificador exige todas as requests/capturas, IDs únicos, `c9.checked_response` e `c9.check_pair` em ambas coortes (sem reabrir capturas privadas para esta auditoria). Todos 20 braços dos dois perfis bem-sucedidos passaram exclusividade, testemunha browser, seis marcadores de handshake, métricas nas cinco barreiras (100 observações), pico monotônico, início zero, sem eventos de pressão/swap, saída natural, remoção e child returncode 0 sem limpeza forçada. `post_capture_tail` é barreira de captura, não RPC extra.

Cada um dos cinco pares por perfil marcou science_passed. Cada braço Rust GN-off apresenta 2112 linhas VI, 6760 terminais e 1872 saved RK4; GN-on 2334, 12755 e 2094 respectivamente; estes contadores se repetem nos cinco pares. Cada braço Python apresenta zero crédito Rust. Não se afirma equivalência binária de todos os resultados; paridade é a definida pelo comparador original.

| Perfil | Motor | Pico mediano (MiB) | IQR (MiB) | Intervalo (MiB) |
|---|---|---:|---:|---|
| VI GN-off | Python | 1047,770 | 4,191 | 1044,301–1093,898 |
| VI GN-off | Rust híbrido | 1057,391 | 10,055 | 1047,996–1062,527 |
| VI GN-on | Python | 1047,180 | 5,602 | 1045,215–1086,469 |
| VI GN-on | Rust híbrido | 1049,680 | 8,859 | 1048,559–1064,445 |

Os cinco picos por motor/ordem do par em bytes (reproduzidos do recibo):
- GN-off Python: 1147035648, 1098665984, 1100496896, 1096101888, 1095028736. Rust: 1109487616, 1108754432, 1098903552, 1114140672, 1098944512.
- GN-on Python: 1139245056, 1103437824, 1095987200, 1097564160, 1098047488. Rust: 1116151808, 1108828160, 1100668928, 1099493376, 1099538432.

Razão pareada Rust/Python, mediana (IQR Q3−Q1): GN-off 1,003575957 (0,010630293), +0,358%, três de cinco picos Rust maiores; GN-on 1,001757725 (0,002913886), +0,176%, quatro de cinco maiores. Razões são descritivas, não prova causal de consumo. Medianas pós-primary current/anon/file (MiB): GN-off Python 1039,270/1010,340/10,211, Rust 1053,824/1022,004/12,930; GN-on Python 1038,824/1009,793/10,211, Rust 1044,238/1012,891/12,809. O primeiro braço Python de cada job possui carga de cache file maior; atribuição ao SO não está controlada. O pico lifetime não se decompõe pela fotografia pós-primary.

## Falhas com checkpoint (não medidas)

Os três checkpoints exatos registram source/tree/profile corretos, ordinal=1, engine=null, completed_pairs=0, memory_evidence=false, rss_pss=ND, promotion_evidence=false; stage=scientific_pair_validation. O bloco de origem envolve `verify_science` completo, incluindo request IDs, DTO, checked_response, comparação de ambas coortes, e no refit snapshot congelado. Não há recibos de sucesso nem memória validada exportada. Não é possível distinguir um predicado concreto, um erro da infraestrutura/comparador ou diferença numérica a partir do marcador. Não repetir cegamente, não abrir logs ou capturas privadas. Se investigado, fazer alteração mínima observacional com marcadores allowlist F9 para localizar predicado antes de qualquer novo benchmark, sem afrouxar tolerância ou alterar produto.

**Limite comum:** carga de memória whole exclusive cgroup v2, lifetime peak sem reset. Inclui Python do harness, servidor, driver, browser e Worker, startup, warmup, primary, captura e teardown; não browser-only, Wasm heap, RPC-only ou RSS/PSS; cache do SO influi. Refit teria dois precursores Python compartilhados fora das folhas medidas, mas não possui resultado válido. Sem evidência temporal ou promoção automática; RSS/PSS permanece ND. Sem mudança de aceites, stable, preview ou encerramento COV/MAX. Série independente do piloto adaptativo já publicado e do benchmark temporal Full45.
