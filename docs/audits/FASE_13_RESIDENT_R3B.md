# Malha adaptativa 2D: piloto privado de sessão residente, R3b

Em cinco pares, a sessão residente **sem reutilizar transições** (C0) teve mediana de **1,195×** contra o caminho de referência A1 e foi mais rápida em quatro pares. **Não se demonstrou ganho adicional com o reuso** (C1): mesmo reduzindo de 4.584 para 3.351 as avaliações físicas nativas, a mediana comparada com C0 foi de 1,004×, com dois pares desfavoráveis. O dado positivo de C0 é exploratório; não identifica a causa e não qualifica a rota. Uma direção de investigação é isolar o custo da sessão sem promover o cache de resultados.

| Contraste (tempo da esquerda / direita) | Solve: mediana · IQR · pares favoráveis à direita | Replay separado: mediana · IQR · pares favoráveis à direita |
|---|---:|---:|
| A1 / C0 | 1,195× · 0,188 · 4/5 | 1,025× · 0,059 · 4/5 |
| C0 / C1 | 1,004× · 0,082 · 3/5 | 1,026× · 0,074 · 4/5 |
| A1 / C1 | 1,047× · 0,083 · 3/5 | 0,988× · 0,024 · 1/5 |

Quartis inclusivos calculados sobre os cinco quocientes de cada contraste; não se multiplicam medianas de séries diferentes. Os 15 pares são completos e independentes no desenho: cinco observações novas por contraste, intercaladas e com ordem alternada dentro de cada contraste. O replay não participa do cronômetro de solve. Resultados de um único DTO adaptativo 2D (49 → 65 → 124 nós), em Chromium 158.0.8127.0, sem SAB. Em cada tentativa uma primeira síntese e replay sem relógio aqueceram o mesmo Worker. A síntese medida inclui a invalidação normal da lease anterior na entrada da RPC. A lease antiga foi rejeitada; a nova produziu replay em paridade. A síntese terminou por limite de refinamento com política convergida e utilizável: isso não prova convergência do refinamento.

A1 é o caminho aditivo sem sessão residente; C0 e C1 compartilham sessão residente com zero hits e 1.233 hits, respectivamente. Os dois braços residentes conservam 24.592 bytes de entrada, 128.352 de saída, seis ACKs, três commits e três solves nativos de Howard. Esses bytes são contadores das fronteiras observadas, não memória de processo. A1 não emite contadores residentes; não se preenchem esses campos com zero. A contagem física de A1 decorre dos 128.352 bytes de saída de avanço a 28 bytes por par, no layout deste fixture. As projeções científicas de solve/replay foram verificadas em binary64, e os contadores e as identidades da resposta foram validados nas 30 tentativas medidas.

[Dados pareados sanitizados](evidence/FASE_13_RESIDENT_R3B_PAIRS.json) (SHA-256 7aee09dec58e73f17fa8108b2dd3d33384135b8a3d6ae799f3d749fbc28b17d1). O JSON preserva relógios, ordem e contadores autorizados; não inclui envelopes, tokens, identificadores, origens ou arquivos locais. As impressões identificam a coleta e os controles privados congelados, mas os Workers privados não são reproduzíveis a partir da main. O corpus público permite conferir os quocientes, não repetir o experimento nem revalidar leases.

Partida fria, SAB, RSS/PSS e decomposição por estágio não foram medidos neste piloto; não há comparação de tempo com Python nem crédito por outras células. A recuperação pública sem SAB não transforma a falha estrita anterior em sucesso. A nota arquiva uma direção de pesquisa, sem mudança de produto na prévia, Automático, gates ou aceite de pacote.
