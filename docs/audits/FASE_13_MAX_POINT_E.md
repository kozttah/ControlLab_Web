# Fase 13 — composição pontual E no Worker (diagnóstico MAX11K/L)

**Escopo e estado:** evidência funcional diagnóstica e aceite localizado MAX11K/L após integração atômica, CI padrão A–G e verificação da preview servida. Não é evidência de desempenho, promoção do Automático ou encerramento da Fase 13. Python permanece referência científica independente. A stable não é alvo desta integração.

## Execuções e identidade

- Diagnóstico isolado MAX11K: [run 51015922469](https://github.com/kozttah/ControlLab_Web/actions/runs/51015922469), job 157503581653, candidato `d1a1ab991332034a6e36c24830867de2937ae78b`, tree `39654f496ae9a7fd1ca4dfa88caae8bf3226b5e2`. Resultado: 149 testes unitários, 30 testes Worker históricos, 14 E; artifact 17529786289, SHA-256 `e00d726d0ddc883a156df203771590a56abbfcf924db18661340000d5f33571b`.
- Diagnóstico conjunto MAX11K/L: [run 51020332906](https://github.com/kozttah/ControlLab_Web/actions/runs/51020332906), job 157518458563, despacho `7e4288ca8bbc5eb5b078acba25f15e3188393aeb`, K `01425d271adc77561b2ed9386d666bb459413b72`, L `2f2d41f3a116482f45bfe4bc4c3c690f2773e300`, tree L `408221ac119294737e59f2f28db42ef0c0a5075e`. Artifact sanitizado 17532372538, 12.794 bytes, SHA-256 `2aff76f1a56fcfb16ffc6c304548d61cecc8577831ec05c7056a68b0cebb9b38`.
- Manifesto `93e24059203828bbca4f501adbd6a4126ddc77c881410bb415780016e67e8984`, Worker `7d5f5ded06785581afcd0fffefb551fc9960d27009f726bb5bd74b36feed3a71`, WASM `e14ac9a5e92bd35c1765c6b2aada70d9052bcd2cebf26e06f3561568f2acb76d`, wheel `dfe40a51f46ea7921a44927967bff171978caa4271a21137bd881e55c5b2d3ad`. O sumário de evidência registra os dez postimages e hashes das oito entradas públicas do ZIP.

## Resultado funcional do diagnóstico conjunto

| Verificação | Resultado |
|---|---:|
| K: unitários | 149/149 |
| K: Worker Chromium | 44/44 (30 anteriores + 14 E) |
| L: oráculos | 22 |
| L: Worker Chromium | 62 (23 cobertura + 9 C + 15 D + 15 E) |
| L: validadores de corpora | 3 |
| L: adversários/validação | 13 |
| Registros completos reavaliados no runner | 39 (9 C + 15 D + 15 E) |

Contagens de testes não equivalem a configurações científicas independentes. A etapa de E inclui seis positivos E/RBCDE, dois casos de recusa contratual, quatro indisponibilidades reais, cancelamento com reexecução, opcional sem fusão e combinações não suportadas. As famílias C/D/E verificam identidade, paridade, preservação do crítico assinado/congelado, ações, trajetórias, custo, admissibilidade e diagnósticos no runner. A evidência de execução E é atribuída à etapa efetiva: amostras RNG, linhas RK4 admitidas, VJP bruto do ator e avaliação terminal LQR; a composição RBCDE exige contribuições distintas C/D/E. No recibo dos positivos E, 132 linhas de propagação admitidas, 144 VJP brutos e 368–386 avaliações terminais; em RBCDE, evidência distinta de C (600–743 linhas terminais) e D (129 linhas de VJP retido). As 144 linhas RNG e 80 linhas de cálculo do retorno permanecem no host; não se atribui essa parcela ao Rust. Não se usa crédito de operações auxiliares, professor ou diagnóstico como substituto da perda principal.

Os 39 registros completos e seus hashes foram validados e reavaliados **dentro do runner efêmero**, antes da geração do recibo público. O artefato externo contém somente metadados, resumos, recibo por caso com hashes/contadores permitidos e JUnit reconstruídos; não contém os registros completos. Portanto a conferência externa do recibo não constitui uma segunda reprodução numérica dos arrays originais fora do runner. O gate mantém a validação integral em execução e não publica dados brutos, pesos, trajetórias, DTOs, identificadores ou logs brutos.

## Integração e condições de aceite (histórico do diagnóstico)

O rebase de K/L preserva exatamente os dez postimages testados, os workflows diagnósticos e o estado anterior. Base main tree `5453d59fc58c2b3f8dd7e3ee81a97f0ea3d3572e`; árvore fonte K `85e3c0c093ea476de5dd579262dfd71a6e990901`; árvore fonte L `a8e91229fdf8f7ffba4cfcd977d12c1bfc40bec0` (antes deste adendo documental). A CI final deve produzir e validar C/D/E com pinos externos distintos, publicar somente recibos sanitizados, preservar os demais gates e verificar os ativos efetivamente servidos pela preview. Os aceites K e L exigem parecer independente e atualização posterior de governança na ordem prescrita; nenhum aceite foi registrado nesta etapa.

## Aceite formal na revisão integrada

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

Parecer independente concluído; os aceites de MAX11K e MAX11L foram registrados na ordem K→L, sem alteração de outros registros. A evidência pública permite conferir a integridade do recibo, não reconstituir os arrays originais. Continua vedada a qualificação de desempenho, promoção Auto ou encerramento amplo da fase por estes testes.
