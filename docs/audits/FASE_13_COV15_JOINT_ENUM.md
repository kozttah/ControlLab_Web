# Fase 13 — Auditoria funcional da VI harmônica conjunta e do refit enumerativo (JOINT04)

**Parecer F9: aprovado no escopo funcional histórico do Worker Chromium real, sem conclusão de desempenho, memória ou promoção do Automático.** A integração equivalente de testes foi revisada separadamente; a CI padrão e a prévia corrente ainda precisam ser verificadas.

## Matriz e resultados

O gate literal de `WP-P13-COV15-JOINT-04-F9-REVIEW` foi executado na candidata exata descrita abaixo. Todos os 32 estágios encerraram com código 0. A F9 recompôs o inventário dos identificadores sanitizados dos JUnit, verificou os recibos de reexecução científica e não encontrou falhas, erros ou skips.

| Evidência | Resultado |
|---|---:|
| Oráculos científicos independentes | 6/6 |
| Casos Worker reais | 179/179 |
| Validação de corpus (incluindo negativos) | 5/5 |
| Testemunhas históricas C/H/E | 39/39 |
| Combinações matriciais positivas | 108 |
| Combinações matriciais rejeitadas por contrato | 54 |
| Casos complementares | 17 |
| Chamadas RPC reais no corpus JOINT04 | 476 |

A matriz cruza VI conjunta com ator, VI conjunta com enumeração e refit enumerativo; custos e terminal; perdas R/B/C/D/E isoladas e combinadas, conforme o contrato. As 54 combinações incompatíveis foram recusadas sem política em ambos os motores. As 108 positivas incluem 12 casos por conjunto de perdas. A comparação independente preservou pesos, históricos, função valor, decisões, ações, trajetórias, custos, chegada e permanência, nas tolerâncias originais. Cada caso tem hashes distintos do registro e do sidecar; o corpus bruto foi revalidado no runner efêmero, nunca publicado.

### Execução efetiva

- A VI e o professor do refit registraram dinâmica, adjunto e terminal LQR nativos no estágio principal; o ator registrou MLP forward/VJP e os termos físicos aplicáveis. R isolado não recebe crédito por RK4/LQR no ator; E isolado usa score, sem adjunto retido; outros termos físicos incluem RK4/terminal conforme necessário.
- Combinações DE/CDE fora do contrato de composição mantiveram o método principal em Python; execução auxiliar do terminal não foi contada como execução do método principal.
- As quatro variantes do marcador de capacidade (24 RPCs, 8 hits) e os quatro grupos de exportação ABI ausente (2 hits por grupo) demonstraram a recusa correta. No HTTP 404 houve 7 hits; os controles Python foram executados e o marcador ausente não invalidou indevidamente o refit assinado suportado.
- Cancelamento nas três fases: completado 1, totais 2/3/3; sem resultado/política após o cancelamento, seguido de retries Rust e Python válidos.
- Automático e legado permaneceram no comportamento existente; não houve promoção.

## Execuções e identidade

- V4: [run 51076346508](https://github.com/kozttah/ControlLab_Web/actions/runs/51076346508), 6/6 oráculos, 173/179 Worker. Os seis testes de falha usavam uma segunda sessão síncrona Playwright enquanto a fixture de módulo permanecia ativa. O problema de infraestrutura foi reproduzido sem abrir navegador; a correção V5 isolou os mesmos seis casos em subprocessos Python, preservando todos os predicados e repetindo integralmente o gate. A falha histórica não foi apagada.
- V5: [run 51085040142](https://github.com/kozttah/ControlLab_Web/actions/runs/51085040142), job 157739910072, conclusão SUCCESS, workflow header `816abcf6e9845d31927e28e4b0a2e500a7755267`. Candidata realmente testada `85051671fb0bc755b713f95174d8eaa0c2f62e8c`, árvore `f148be87200fa26f4ab1fcb5fd84ac7f09206e02`. Produto de referência `60598f071314bcac68c47a392caed2d93f112c14`, árvore `55f784cfe85f4dfe44b3beb394ec4367bc410ae2`, Chromium 151.0.7922.34. Manifesto dos 48 ativos verificado: `712680b0ab47127e40e25a6241c4d44e8bcc6414a7816374b238280e6ee14361`.
- [Arquivo sanitizado](evidence/COV15_JOINT_ENUM/JOINT04_V5_sanitized.zip) do artefato 17558629131, 71.767 bytes, SHA-256 `146b9e9396401fba3f45eed9882680e86a6bbf22db0c3704877767e9ad3d44ef`, exatamente oito membros permitidos:
  
| Membro | SHA-256 |
|---|---|
| ORACLE.xml | `22330c7eedce6fb1d5d44b8b0e7e3683d2516bb881964526c27d5d134a604c4a` |
| WORKER.xml | `4964d3467ebd089f8fc2ea815143e9b8e5cb71cc0967f2e972b9bc89ecda4cae` |
| CORPUS.xml | `c3af768a32d2e880e7a38b9ca05334ad32f8d8f555cd019532d2a54099c6b798` |
| legacy-receipt.json | `89579e6d03e0eca63edb9691c2525b43939649b3262f08eeb8fd79c7f4254b4f` |
| joint-receipt.json | `a3c41200cdd75a5ff7b29191743b45847940000d27189d26963ee47b1043de67` |
| status.json | `302b21a37fe41192af8f11af23b51358164d7159839c889ee072d9cbf381b0ff` |
| pin.json | `426a74dfe6f7394fc1690b138b35a2db283df7a7b1a4152ff66ac90195ee9f83` |
| release-manifest.json | `712680b0ab47127e40e25a6241c4d44e8bcc6414a7816374b238280e6ee14361` |

## Integração e limitações

A F9 verificou o rebase `f358bc37278a32fee970904eb417dc1c8eb23cee` (árvore `b0a496b486c4d12fedfc6251ccc8fa1b2b63dca1`, pai `53979ebdeeb2e9a4db851da2db3d85f4b7e5f469`): quatro blobs idênticos à candidata histórica, sem outras alterações. Os 15 commits intermediários incluíram somente documentação e experimentos paralelos isolados, além dos wrappers de diagnóstico, sem modificar o produto ou a CI principal. Não se atribui retroativamente a execução histórica à nova SHA.

A CI padrão passa a recolher os seis oráculos no B e 179 Worker + 5 corpus e recibo JOINT atual com pin independente em D/G, preservando os 39 recibos C/H/E e 8 ADAPT. A validação atual (todos os oito canais verdes, recibos atuais e manifesto efetivamente servido pela prévia) permanece pendente. Nenhuma mudança de método, tolerância, orçamento ou escolha Automático. O próximo gate COV15 de cobertura global e desempenho, e a extensão MAX, permanecem abertos.
