# Handoff — WP-P13-MAX-11D-F9-POINT-C-GATE

## Escopo do aceite localizado

Parecer científico e de integração do refit VI harmônico para alvo pontual com terminal LQR, crítico congelado e ator MLP, nas perdas C isolada e R+B+C, contorno terminal zero (custo de estágio unitário) e contorno terminal quadrático (custo de estágio 0,7 + xᵀIx + uᵀIu). O pacote satisfaz seu comando de aceite registrado e os gates D/G padrão na main. O gate geral E permanece bloqueado, portanto este **não** é aceite A–G integral, da preview publicada, da fase, de desempenho, de recursos ou do Automático. Não se estabelece relação causal entre as falhas de E e a integração.

## Checklist de aceite

| Item | Critério | Escopo | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API/contrato | Worker real | DTOs C/RBC, contorno terminal zero (custo de estágio unitário) e contorno terminal quadrático (custo de estágio 0,7 + xᵀIx + uᵀIu), crítico assinado preservado; Rust explícito híbrido, Python/Auto/legado preservados. | CONFORME |
| 2 | Status/proveniência | Etapa ator | Contadores C de amostragem, objetivo retido, VJP e terminal no mesmo ator, limitados pelos agregados e com professor/diagnóstico separados. Não se credita terminal auxiliar como método principal. | CONFORME |
| 3 | Testes científicos | C/RBC | Oráculo explícito Python, pesos do ator, histórico, validação, políticas, trajetórias, custos, chegada/permanência e admissibilidade dentro da tolerância; 2/2 chegadas e 2/2 permanências nas quatro configurações. | CONFORME |
| 4 | Independência | Corpus | Revisor distinto dos autores do produto e do gate validou os nove JSON reais e sidecars do candidato e 18 JSON adicionais de D/G com o oráculo V3, sem fabricar prova. | CONFORME |
| 5 | Ownership | Integração | Dois testes V3, CI D/G para pin e corpus e documentação sanitizada; sem alteração de produção, oráculo relaxado ou modificação de outros aceites. | CONFORME |
| 6 | CPython/Pyodide | Worker Chromium | Gate isolado completo 33/33 e integração D 143/143, G 277/277; todos sem skip, erro ou falha. Manifestações de origem, árvore, Worker, WASM e ativos verificadas. | CONFORME |
| 7 | Schema | Preservado | Sem novo schema de produto; corpus obrigatório, fixação externa de fonte/árvore/manifesto, hash por entrada; crítico imutável. | CONFORME |
| 8 | Artefatos/testes | Aceite específico | Comando normativo executado na árvore isolada, 23 regressões antigas + 9 casos Worker + 1 corpus; verificação independente das 33 testemunhas de teste e 420 casos dos dois jobs padrão, sem substituir os gates. | CONFORME |
| 9 | Experimental | Sem promoção | Auto continua Python neste recorte; nenhuma medida de desempenho, memória ou partida fria nesta aprovação; sem extensão a D/E, treinamento conjunto ou outros métodos. | CONFORME |
| 10 | Falhas e limites | Casos negativos reais | Ausência de domínio/terminal e HTTP 404 geraram UNSUPPORTED_MODEL/wasm_unavailable, sem resultado, e retry Auto comparado ao Python. Cancelamento após progresso 1 e retry na mesma sessão com crítico congelado. CD/CE mantêm fallback híbrido auxiliar, sem crédito nativo principal. | CONFORME |

## Identidade, evidências e comandos

O [diagnóstico V3, run 50972945648](https://github.com/kozttah/ControlLab_Web/actions/runs/50972945648/job/157362525690), executou o comando de aceite do PROJECT_STATE na árvore privada congelada: commit `f5064dfcb02f76d960504cb2ae41219ba976c288`, árvore `a54f11488060b62f5a148c94b840ae25921b9f74`. Governança, formato, build, 23 testes antigos, 9 Worker e 1 corpus passaram, sem skip/falha/erro. [Artefato 17510144477](https://github.com/kozttah/ControlLab_Web/actions/runs/50972945648/artifacts/17510144477), 61.989 B, SHA-256 `22da1383e3cdd3a6fdfaf96fb5c79e2da0a76ca5a169e61c9a400937ac9b4d0a`. A [auditoria diagnóstica](../FASE_13_MAX_POINT_C.md) documenta os contadores por perfil e a evidência sanitizada.

A integração exata na main `a3512813ef43fd46dde7b71eb107f0d63042484b`, árvore `993792734b89f4b49c0bdcd8489d771abfd00a27`, preserva os dois testes V3 e a identidade do produto. [CI padrão, run 50973883438](https://github.com/kozttah/ControlLab_Web/actions/runs/50973883438), tentativa 1:

| Job | Testes JUnit | Artefato | ZIP SHA-256 |
|---|---:|---|---|
| D 157365617354 | 143/143 | 17511024289 (304261 B) | `3e3ce179094ec4cc528e0c023e008ae385db8885bf6f2150fa0cb5d86244d607` |
| G 157365617729 | 277/277 | 17513985405 (400635 B) | `b091ebf2f567ee8ec49adf8c1599672af35f3e8648a3481e40baad8278be36ff` |

F9 baixou ambos os ZIPs, conferiu hashes e JUnit (zero skip/falha/erro), resultados de jobs e pins, e validou novamente os 18 JSON reais (nove por job), incluindo sidecars. Manifesto de 48 ativos SHA-256 `a5067ab7b8078ba4bfa546a230c55904974e1caadddbab70022cd4b9ad7814f6`, Worker `51d38a8272735f63505be9b1e06e0272543be8082ab238fd5f81e8f368d779eb`, Wasm `e14ac9a5e92bd35c1765c6b2aada70d9052bcd2cebf26e06f3561568f2acb76d`, wheel `aac378fad3b7fd7d5364f9246afc851917e8646a567b7ec6de442097da3278bb`, app `4074aa12e148f1dd1d0316de86518d44d6c6da70bbabc29c2c00611a5a3e2c88`. A paridade compara os resultados transportados, não bytes intermediários anteriores à serialização. Os brutos permanecem nos artefatos do GitHub, sem copiar pesos ou dados brutos ao repositório.

## Bloqueio geral E: não resolvido

Ambas as tentativas de CI padrão no mesmo SHA concluíram 7/8 jobs com E vermelho; não há prova de regressão nem de ausência de causalidade. Na primeira, [job E 157365617405](https://github.com/kozttah/ControlLab_Web/actions/runs/50973883438/job/157365617405), Firefox viewport 1180 passou; viewport 390 falhou esperando o segundo download (config-only, limite 30 s) em `test_optimal_control_e2e.py`. Na segunda, [job E 157392636634](https://github.com/kozttah/ControlLab_Web/actions/runs/50973883438/job/157392636634), ambos 1180 e 390 falharam no primeiro RPC optimal_control.prepare (45 s). D e G voltaram a concluir com sucesso nessa tentativa (157392721032 e 157392639401). Não repetir o CI para obter verde por acaso: diagnóstico limitado da causa obrigatório antes de afirmar integridade geral/release/preview. A prova funcional específica de D/G não elimina essa dívida.

## Revisão independente

- Revisor independente: F9 (segundo revisor do produto/gate, reexecutou validações científicas do corpus).
- Commit SHA auditado: a3512813ef43fd46dde7b71eb107f0d63042484b.
- Data (UTC): 2026-12-22.
- Veredito F9: accepted exclusivamente para WP-P13-MAX-11D-F9-POINT-C-GATE, escopo localizado acima, com E e release geral bloqueados.

Sem ampliar o aceite de MAX11D para MAX06, MAX11 completo, COV15, MAX20 ou Fase 13, nem mudar Automático ou stable. Não alterar aceites históricos.
