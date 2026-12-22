# Handoff — WP-P13-MAX-11H-F9-POINT-D

## Escopo

Aceite localizado da composição D isolada e R+B+C+D no refit VI harmônico em duas etapas, alvo pontual LQR, crítico Python assinado/congelado e ator MLP, Rust explícito. A referência científica Python, Auto e preferência omitida permanecem preservados. Não qualifica desempenho, uso de memória, partida fria, promoção do Automático, perda E, treinamento conjunto, outros métodos ou fechamento de MAX11, MAX20, COV15 ou da Fase 13. A aprovação dos gates de integração e da preview refere-se à revisão identificada abaixo; não é autorização de release stable ou garantia de gates futuros.

## Checklist de aceite

| Item | Critério | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | Contrato | Worker real | D/RBCD e seis perfis matematicamente válidos; dois casos unitário/terminal quadrático recusados por contrato. Marcador interno e callbacks conforme F1/F7; nenhum DTO novo ou expansão pública de rota. | CONFORME |
| 2 | Proveniência | Mesmo estágio | Professor e ator nativos onde exigido, D rollout, RK4 retido, VJP entrada/parâmetros, terminal e fusão quando presente; C independente no RBCD. Soma global e limites disjuntos confrontados com execução real. Diagnóstico Python, sem crédito de auxiliares ao principal. | CONFORME |
| 3 | Oráculo científico | CPython independente | Gradiente de trajetória escalar e diferenças finitas, retorno/contato/invalidez, Adam, sinais de cancelamento, caminhos fundido, separado e fusão recusada. Custos unitário e quadrático e condições terminais comparados. | CONFORME |
| 4 | Paridade | Worker real | Seis positivos com mesmo crítico Python assinado antes/depois e semente 0; comparação de pesos, históricos, termos, gradientes expostos, validação, ações/trajectórias, custos/admissibilidade, 2/2 chegadas e permanências em cada braço. Não é igualdade de todos os intermediários binários. | CONFORME |
| 5 | Ownership | F9 | Integração de testes Worker/oráculos/corpus, pinos D/G e resumo sanitizado; sem alterar código científico ou aceites anteriores. | CONFORME |
| 6 | CPython/Pyodide | Gates e corpus | Diagnóstico 82/82 e 24 registros reais revistos; D e G padrão passaram com corpus C+H obrigatório e revalidação independente de 24 registros em cada job, sem skip/falha/erro. | CONFORME |
| 7 | Schema | Preservado | Sem alteração do contrato; assinatura/hash do crítico e origem, árvore, manifesto e hashes de registros verificados. Corpus ausente/incompleto ou contraditório recusado. | CONFORME |
| 8 | Artefatos | CI e preview | CI padrão 8/8 verde no SHA exato, D/G com JUnit e corpus, manifesto de 48 ativos; canais Pages, binário Wasm, Worker, wheel, app e service worker conferidos no artefato servido. | CONFORME |
| 9 | Experimental | Sem promoção | Auto/legado Python sem crédito nativo principal, E/RBCDE fallback auxiliar apenas, sem qualificação de tempo, memória ou estabilidade de gates futuros. Stable preservada. | CONFORME |
| 10 | Falhas e recuperação | Worker real | Quatro negativas de backend e os dois casos inválidos, ausência opcional da fusão, cancelamento pós-progresso e retry na mesma sessão. Mutantes de contadores, pin, estados, pesos e diagnóstico recusados. | CONFORME |

## Evidência e identidade

O [diagnóstico 50998252840](https://github.com/kozttah/ControlLab_Web/actions/runs/50998252840/job/157444866009), candidato privado 50831a03517a5c818c893210fd209204bb3c2988, árvore fadad3508b2463b9044889f5dbff7b234eb57562, artefato [17521594342](https://github.com/kozttah/ControlLab_Web/actions/runs/50998252840/artifacts/17521594342), 332326 B, SHA-256 86ea727d341c9b1ad16bb012fdc1e73f7688f19c72d360853e8c9870777a2e64, validou 82/82 testes sem skips/falhas/erros. A auditoria independente repetiu os verificadores em 24 testemunhas reais (9 C e 15 D), conferiu hashes e pinos. A [auditoria do diagnóstico](../FASE_13_MAX_POINT_D.md) mantém a matriz científica, contadores observados e limitações históricas, com resumo numérico sanitizado. Não copiar os registros brutos ao repositório.

A integração exata na main 817565b4307474b7b29424a7fc6983a8afce7155, árvore 6ca4e6aa1d4371bdaa6b13d4b39adfd748d2b78c, concluiu a [CI padrão 51000503384](https://github.com/kozttah/ControlLab_Web/actions/runs/51000503384): 8/8 jobs A–G, incluindo E, com sucesso. O parecer independente conferiu ambos os JUnit, 24 registros C/H e sidecars por job, os dois pinos externos e o replay científico. Contagens referem-se aos casos JUnit, inclusive parametrizações e sobreposição entre D/G; não equivalem a configurações científicas independentes.

| Job | Testes JUnit aprovados | Artefato | ZIP SHA-256 |
|---|---:|---|---|
| D 157452222123 | 162 | 17523800479 (374004 B) | 53e8a008f084e7dd908ec0753dd90cd7533b71db2b50af2b43361809106c626e |
| G 157452222127 | 296 | 17524521586 (471014 B) | de1811d9001f6bc7a882d200353044f01df04230c34191a14ae728c887f88724 |

D/G zero falha, erro ou skip; corpus íntegro. A matriz de resultados reafirma D/C no ator, professor separado, diagnóstico host, E/RBCDE sem crédito principal, e a recuperação segura do crítico congelado. Não se atribui aceleração pela mera presença de Rust.

## Preview e stable

A [preview publicada](https://kozttah.github.io/ControlLab_Web/preview/) foi verificada por HTTP com canal apontando para 817565b4307474b7b29424a7fc6983a8afce7155 e manifesto de 48 entradas. Os bytes efetivamente servidos dos cinco ativos abaixo têm tamanhos e hashes iguais aos declarados no manifesto; a integridade da distribuição desse SHA foi confirmada após CI.

| Ativo | SHA-256 |
|---|---|
| Manifesto preview | 9595754ad2cf8c3ac1c2ab1581c6b2c21d363769023f76a6f1fa5e001da72ef8 |
| App | 4074aa12e148f1dd1d0316de86518d44d6c6da70bbabc29c2c00611a5a3e2c88 |
| Service worker | 7073b3369993993569f177ebc6a63223a5c0988aef62fcc04690c043700ced02 |
| Worker | f8f8e96f7490c582d148f8a50162072ff04f2472473b3f4d2ed681f0520946b9 |
| Wasm | e14ac9a5e92bd35c1765c6b2aada70d9052bcd2cebf26e06f3561568f2acb76d |
| Wheel Python | 58fafb0aa6b948ae11b32792ab4762ae51d8ccd85c94bfd78aa2712ee0412de9 |

O canal stable permanece na revisão 42a0811792c3f160f73b42e14dbf6de52f88e591; seu manifesto independente (prefixo SHA-256 2bc6a2f9) e quatro ativos correspondentes foram verificados sem mudança. Não publicar stable ou promover Auto.

## Revisão independente

- Revisor independente: F9, com segunda revisão independente dos resultados e corpus.
- Commit SHA auditado: 817565b4307474b7b29424a7fc6983a8afce7155.
- Data (UTC): 2026-12-22.
- Veredito F9: accepted exclusivamente para WP-P13-MAX-11H-F9-POINT-D no escopo acima.

A CI A–G e a preview foram verificadas nesta revisão. A perda E é o próximo trabalho funcional separado; não há aceite antecipado de outros pacotes ou resultados futuros.
