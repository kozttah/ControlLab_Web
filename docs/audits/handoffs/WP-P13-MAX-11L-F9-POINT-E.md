# Handoff — WP-P13-MAX-11L-F9-POINT-E

**ACCEPTED_BY_F9 — aceite funcional localizado; sem qualificação de desempenho.**

Run conjunto 51020332906: 22 oráculos, 62 Worker Chromium, 3 corpora, 13 verificações adversárias; 39 registros completos avaliados no runner (C9/D15/E15). A referência Python e os oráculos independentes permanecem; o recibo externo contém somente hashes, contadores permitidos e resultados categóricos, sem dados brutos. Preservam-se as verificações anteriores de C/D, com os substitutos contratuais DE/CDE no teste histórico de família D, pois E/RBCDE agora são suportados no escopo novo. Cadeia H anterior e seus artefatos históricos estão intactos.

A CI final preserva as seleções de testes e os critérios científicos, com a pinagem C/H/E e verificação interna integral, sem publicar payloads ou logs brutos. O aceite L é registrado após o aceite K, mantendo os demais registros de governança intactos. Conferir [auditoria](../FASE_13_MAX_POINT_E.md) e [sumário sanitizado](../evidence/MAX_POINT_E/MAX11KL_DIAGNOSTIC.json).

CI padrão A–G, artefatos sanitizados e preview servida conferidos na revisão abaixo. Sem alegação de desempenho, Automático, release ou encerramento de fase.

## Checklist de aceite (Apêndice E)

| Item | Critério | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | Contrato | K/L | VI refit point LQR E/RBCDE em duas etapas, crítico congelado, capacidades privadas, sem confiar em DTO. | CONFORME |
| 2 | Proveniência | K/L | Forward/VJP e E score RK4 admitido e terminal na etapa ator; C/D independentes em RBCDE; professor/diagnóstico sem crédito principal. | CONFORME |
| 3 | Oráculo científico | K/L | Referência Python preservada, 22 oráculos conjuntos independentes (incluindo score E, diferenças finitas e Adam). | CONFORME |
| 4 | Paridade | K/L | Seis positivos E/RBCDE; crítico assinado/congelado, pesos, histórico, ações e diagnósticos comparados, sem extrapolar igualdade dos arrays não publicados. | CONFORME |
| 5 | Ownership | K/L | Cinco postimages F9 exatos: CI, oráculo, dois testes Worker e validador/recibo; nenhuma alteração científica da frente produtora. | CONFORME |
| 6 | CPython/Pyodide | K/L | 149 unitários e 44 Worker K, diagnóstico conjunto com 62 Worker L; CI padrão D/G 183/317 e 39 registros cada, sem skips. | CONFORME |
| 7 | Schema e segurança | K/L | Pinos externos, hashes e identidade; mantidos contrato e dados brutos dentro do runner, artefatos sanitizados. | CONFORME |
| 8 | Artefatos | K/L | CI padrão 8/8, manifesto e cinco ativos preview confirmados pelo conteúdo servido. | CONFORME |
| 9 | Experimental | K/L | Auto e legado permanecem Python para perfis testados; sem promoção, conclusão de desempenho ou de fase. | CONFORME |
| 10 | Falhas e recuperação | K/L | Duas recusas contratuais, quatro negativas de backend, optional unfused, cancelamento com retry e combinações não suportadas. | CONFORME |

## Evidência final e parecer

Integração científica K `2c748e6d9aecd56111d7e3265c4249bae79690a1` (tree `85e3c0c093ea476de5dd579262dfd71a6e990901`), L `48e45bdb633853045aed4b990b298a0222046695` (tree `a8e91229fdf8f7ffba4cfcd977d12c1bfc40bec0`), e revisão final com documentação efetivamente testada `5321a74797765f0427175da2563cba72e8fa25b7` (tree `39848b36cddf9df5caba3e61574bf66b96f53f04`). A [CI padrão 51024968186](https://github.com/kozttah/ControlLab_Web/actions/runs/51024968186) passou 8/8 jobs A–G, inclusive E. D e G geraram e validaram, em seus respectivos runners, os 39 registros C9/D15/E15 e os respectivos pinos externos e sidecars; recibos públicos sanitizados conferidos independentemente. Os 18 hashes brutos idênticos entre D/G correspondem a casos determinísticos de negativas/recusa/fallback; os 21 restantes diferem. Identidade de hash de casos determinísticos não significa reuso dos corpora: os jobs geraram e verificaram seus próprios registros. Não houve skip/falha/erro. Contagens JUnit incluem parametrizações e sobreposições entre jobs, não configuram 500 experimentos científicos independentes.

| Job | Casos JUnit aprovados | Registros C/D/E | Artifact | SHA-256 ZIP sanitizado |
|---|---:|---:|---:|---|
| D 157534155222 | 183 | 39 | 17534047666 | `3c5bfe8a2b96a458ea6dedd3e863083600fa0594014f91fcab47ed26f50a7d9c` |
| G 157534155022 | 317 | 39 | 17535226090 | `132489641ecdb89139b72cb25fc098a8e6b63be19fbe0400a9dc1b33fd7658cb` |

A [preview servida](https://kozttah.github.io/ControlLab_Web/preview/) apontava para `5321a74797765f0427175da2563cba72e8fa25b7`; manifesto `93e24059203828bbca4f501adbd6a4126ddc77c881410bb415780016e67e8984` (48 ativos). Os cinco ativos abaixo foram conferidos por HTTP (tamanho e SHA-256), iguais aos declarados no manifesto e à revisão verificada. O canal stable permaneceu em `42a0811792c3f160f73b42e14dbf6de52f88e591` (46 ativos; manifesto com prefixo 2bc6a2).

| Ativo servido | Bytes | SHA-256 |
|---|---:|---|
| app/main.js | 2334004 | `4074aa12e148f1dd1d0316de86518d44d6c6da70bbabc29c2c00611a5a3e2c88` |
| service_worker.js | 21916 | `b59c5d7b3f84a30ed3c2346e6aed3856f18d0219ebbdd1fbe3ba42caa81f61d8` |
| worker/pyodide_worker.js | 238249 | `7d5f5ded06785581afcd0fffefb551fc9960d27009f726bb5bd74b36feed3a71` |
| wasm/optimal_control_rust.wasm | 171865 | `e14ac9a5e92bd35c1765c6b2aada70d9052bcd2cebf26e06f3561568f2acb76d` |
| wheels/control_lab-1.0.0-py3-none-any.whl | 883198 | `dfe40a51f46ea7921a44927967bff171978caa4271a21137bd881e55c5b2d3ad` |

Parecer F9: accepted exclusivamente para WP-P13-MAX-11L-F9-POINT-E, revisão final efetivamente testada `5321a74797765f0427175da2563cba72e8fa25b7`. Código científico L integrado em `48e45bdb633853045aed4b990b298a0222046695`; o candidato diagnóstico separado conserva suas próprias identidades e não é confundido com a revisão aceita.
