# Handoff F9 — WP-MNT17-13-F9-CLOSE

Auditoria da manutenção herdada na linha 2.0. Não é fechamento documental da Fase 1, aceite do controle ótimo ou promoção da linha 1.x. Os doze handoffs dos WPs herdados estão aceitos e validados no estado (202 aceitos / 215 totais no candidato, 15 dos 18 pacotes da Fase 1). As dependências imediatas PVM, observador TS, gráficos, SDP e governança estão aceitas.

## Candidatos e correção da infraestrutura

- Baseline: 2731fd784bb95ceb46671b8a8b72b0021ffd5277, [baseline da Fase 1](../V2_PHASE1_BASELINE.md).
- Candidato anterior 44b02d079fae0911ebbdf1f8c2a2405f3cb2ba1b, árvore 6450f3f2352059a32314151eb86895bbdb2fbe6b. [CI 48684276297](https://github.com/kozttah/ControlLab_Web/actions/runs/48684276297): A, B nos dois perfis, C, D e F passaram; E e G falharam na mesma asserção de overflow da comparação móvel. Sem aceite para esse SHA.
- O probe antigo injetava somente styles.css, mas a página distribuída já carregava a segunda folha com os estilos da comparação. O harness corrigido replica os links carregados na ordem a partir do index distribuído, com verificação same-origin e falha explícita de carregamento; teste exprime essa igualdade sem afrouxar a asserção de geometria, numérica ou de replay. O patch de harness não altera produto, CSS, CSP ou esquema.
- Teste independente no Chromium 158 a 390 px: com o probe antigo, largura CSS 358,797 px, clientWidth=scrollWidth=355, apenas a primeira folha (o ambiente local passa e não reproduz o overflow do CI). Com o probe corrigido, largura CSS 366,594 px, clientWidth=scrollWidth=363 e as duas folhas iguais à entrada real. Quatro testes independentes passaram na revisão corrigida: comparação móvel e galeria da Fase 16, ponteiro e teclado, em 47,13 s.
- O commit 9cee44294dd59aae8e3d97cb3a23bfe25e2caa82, árvore bd9cf4ddd2f5384b98dd42b21643f776187a6602, passou os oito jobs na [execução A–G 48687927776](https://github.com/kozttah/ControlLab_Web/actions/runs/48687927776): A Python static; B CPython core_no_sdp; B CPython sdp_available; C Web contracts and unit; D Real browser Wasm; E Browser integration and external gate; F Browser security; G Artifacts and release gate.

## Evidência da manutenção

| Área | Pareceres anteriores |
| --- | --- |
| Qualidade estática, HTML dinâmico e fronteiras de erro | [F9 qualidade](WP-MNT17-01-F9-QUALITY.md), [F8 DOM](WP-MNT17-02-F8-DOM.md), [F9 erros](WP-MNT17-03-F9-ERRORS.md) |
| Modelos, dispatcher e PVM | [F1 modelos/RPC](WP-MNT17-04-F1-RPC-MODELS.md), [F1 PVM](WP-MNT17-05-F1-PVM.md) |
| Observadores, protocolo Worker e vistas | [F5 observadores](WP-MNT17-06-F5-OBSERVER.md), [F7 protocolo](WP-MNT17-07-F7-PROTOCOL.md), [F8 vistas](WP-MNT17-08-F8-VIEWS.md) |
| Workspace, gráficos, SDP e governança | [F8 Workspace](WP-MNT17-09-F8-WORKSPACE.md), [F8 gráficos](WP-MNT17-10-F8-CHARTS.md), [F6 SDP](WP-MNT17-11-F6-SDP.md), [F9 governança](WP-MNT17-12-F9-GOV.md) |

| Métrica | Baseline | Candidato |
| --- | ---: | ---: |
| Inventário AST de locais de HTML dinâmico | 213 | 205 |
| Débito Ruff com fingerprint, blocos / arquivos | 2.606 / 159 | 2.070 / 146 |
| Estado ativo PROJECT_STATE, bytes | 422.384 | 102.729 |
| models.py / rpc.py / pvm.py, linhas | 2.657 / 4.458 / 4.377 | 47 / 614 / 54 |
| ts_observer.py / native_core.py, linhas | 2.554 / 6.206 | 661 / 1.582 |
| protocol.ts / workspace_dock.ts / scientific_chart.ts, linhas | 3.211 / 3.183 / 3.586 | 225 / 2.563 / 3.091 |

O arquivo ativo preserva 183 registros completos em arquivo de histórico verificável. São 32 capturas amplas revisadas, sem novas ou modificadas na guarda. Nenhum arquivo de contracts/ mudou em relação à baseline. Linhas são das fachadas/módulos de entrada, não dos conjuntos extraídos; não se declara ganho de desempenho ou memória científica. A contagem AST não se confunde com a estimativa textual de 220 da baseline.

O comando exato de governança e pytest de oráculos/segurança passou localmente na árvore de produto anterior à correção da infraestrutura: 426 testes, sem skips; build com 47 ativos, manifesto local SHA-256 0f133e1d7ccf97503c7b2b96073058809cde90c3ba46904799f637b050438941. Sete jornadas independentes Chromium/Pyodide passaram nessa árvore, incluindo 20 revisões rápidas, cancelamento/recuperação do Worker, replay/restauração, TF discreta, TS/PDC/observador, derivação TS e PVM passivo. Cinco casos ficaram fora pelo filtro, sem skip em runtime. O CI verde e os testes do harness corrigido verificam o candidato final.

**Limitação PNG:** Chromium/CSP bloqueia imagem blob na base da extração e no candidato. SVG e CSS offline foram verificados. Não se atribui o defeito à refatoração nem se relaxa CSP; registrar correção própria. Para o fechamento final, transferir matriz J-01 a J-08, CI atribuído, limitações e fluxo main/preview; README, Wiki e manuais serão tratados no WP-V2-P01-05-F9-CLOSE.

## Checklist do Apêndice E

| Item | Evidência independente |
| --- | --- |
| 1. | Doze handoffs aceitos, dependências conferidas em governança; contratos, schemas e fixtures inalterados. |
| 2. | Status, diagnósticos e fronteiras de falha preservados; 32 capturas revisadas sem novas ou alteradas. |
| 3. | Oráculos independentes analíticos, negativos e de formato verificados; não há novo método científico. |
| 4. | Árvores, manifestos, comparação da baseline e evidência real de navegador ancorados; comparativo do harness isolou a omissão. |
| 5. | Auditoria sem editar produto ou estado; correção auxiliar restrita ao harness/testes e dívidas mecânicas de formatação. |
| 6. | Chromium/Pyodide real, suíte oráculos/segurança local e oito jobs A–G verdes para o SHA final. |
| 7. | Sem migração de schema, reclassificação de maturidade ou mudança da linha estável. |
| 8. | Logs de CI, hashes e métricas acima, sem inferir desempenho ou publicação por tamanho de código. |
| 9. | CSP e R-23 preservados, SVG testado, PNG preexistente não anunciado como aprovado. |
| 10. | PNG e diagnósticos de exceções ficam como insumos de correções próprias; README/Wiki/manuais no fechamento final posterior. |

## 5. Registro de aceite

- Revisor independente: F9.
- Commit SHA auditado: 9cee44294dd59aae8e3d97cb3a23bfe25e2caa82.
- Data (UTC): 2026-12-11.
- Veredito F9: accepted.
