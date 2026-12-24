# Handoff F9 — WP-P13-WG-MP10-F9-OPT-DIAG

**Parecer:** accepted, exclusivamente diagnóstico de engenharia composto MP07+MP08+MP09, no escopo prospectivo do comando MP10. MP04 permanece PENDING/inconclusivo. Nenhuma promoção pública, seleção Automático, alteração de stable/EPI/MAX, ou alegação física/temporal.

## 1. Identidade e execução

Run [51644362335](https://github.com/kozttah/ControlLab_Web/actions/runs/51644362335), workflow main `e6ca4f1da619377ea64f4879b4bc75f6a4ae2159`, candidato isolado `45a4e2cb2ed8489a07dd444a038cc59757bcc4a5`, árvore `ab9440504db6d78f9236f698f25befe38ee98c28`, manifesto SHA-256 `e6cc1272b673413f758748b9bd3360a43aebeac1b96a2d528dbb901a64922903`, 48 ativos, Chromium151.0.7922.34, adaptador software. Preflight 68/68 offline, 34 casos coletados, 11/11 Node, build e release verificados. Execução distribuída em 10 células congeladas e 7 adversários, todas aprovadas pelo wrapper de diagnóstico; não se afirma execução literal num único processo. O wrapper chama o comparador original MP04 sem alterar limiares e preserva sua conclusão negativa; exige os três braços auditados e observação native/replay separada. Não houve alterações na matemática, sementes, custo, pontos, limites ou critério de chegada; VANT executou efetivamente 40 atualizações, 41 checkpoints e 81 teachers em todos os braços. Sete adversários MP03 íntegros (incluindo cancelamento, corrupção, perda, timeout, recurso e ausência de rota pública), positivo 6D reproduz 76 operações nativas, 29.472 linhas, 1.387 avaliações f64 evitadas.

## 2. Resultados efetivamente observados

| Perfil | Propostas | Replays grupo | f64 líquidas evitadas | Submissões/leitura | Chegadas comuns |
|---|---:|---:|---:|---:|---:|
| 6D s0/u2 | 29.472 | 24.000 | 1.387 | 76 | 2/8 |
| 6D s9/u2 | 29.274 | 24.000 | 2.008 | 76 | 1/8 |
| 6D s17/u2 | 28.926 | 24.000 | 1.891 | 76 | 0/8 |
| 12D s0/u2 | 56.352 | 16.821 | 12.826 | 252 | 0/8 |
| 12D s9/u2 | 56.508 | 16.848 | 14.453 | 252 | 1/8 |
| 12D s17/u2 | 56.427 | 19.656 | 11.468 | 252 | 6/8 |
| 20D s0/u2 | 94.611 | 21.114 | 28.880 | 422 | 2/8 |
| 20D s9/u2 | 94.527 | 29.852 | 23.460 | 422 | 1/8 |
| 20D s17/u2 | 94.329 | 31.280 | 21.376 | 422 | 0/8 |
| VANT6D s0/u40 | 410.346 | 334.080 | 24.215 | 1.064 | 4/8 |

Total 950.772 propostas/linhas observadas, 43.775 replays vencedor, 223.382 linha, 541.651 grupo; 141.964 evitadas líquidas (14,93%). 1.010/1.657 grupos iniciais integralmente refeitos por unresolved_row, nenhum grupo de descida refeito. Razões de linha: 19.892 boundary, 11.677 near_tie, 5.987 no_proposal; zero discrepancy/nonfinite/duplicação e nenhuma outra razão de grupo. Conservação por teacher/estágio/grupo auditada (126 teachers), 3.314 dispatch/readbacks, 10 bindings +3.304 reusos, 68 uploads de modelo+3.246 reusos, 58.688.216 B upload /73.180.272 B readback; zero erros, uso invalidado e recursos desconhecidos. VANT40 532/532 grupos iniciais refeitos; 24.215/410.346 avaliações evitadas (5,90%). Não equivale a redução de tempo, todas as propostas continuam sendo executadas, e não é medida de memória global.

## 3. Comparação científica e disposição

Os 7 casos historicamente comparáveis V2 (`f8887cb22510973b2d849677f2db1c27a0cd99e1`, árvore `5e0daf0623641cd845a5e86a1e4ca22879ac7569`, run51600922559) repetiram hashes de dados congelados, contadores e chegadas, com 667.305 propostas/68.248 evitadas (10,23%), sem mudança de trabalho numérico. Pequenas diferenças históricas de métricas float permanecem da ordem de arredondamento; não se afirma igualdade bit a bit de recibos. 20D anterior MP incompleto; razão de cobertura nativa antes/depois ND para estes três casos, porém referências f64 históricas mantêm contadores e novo comparador triplo conclui nos três (283.467 propostas,73.716 evitadas,26,01%). O 20D s0 também reproduz MP07/MP09 funcional anterior. VANT40 MP/Python W/resíduo/trajetória/gradiente exatamente zero; MP/Rust max W3,33e−16, trajetória6,94e−15, gradiente1,91e−17. 20D s9 MP/Python máximos W2,22e−16, trajetória3,86e−16, gradiente7,37e−18; demais 20D MP/Python exatamente zero nesses indicadores. Todos os 30 braços auditados têm critérios próprios verdadeiros, mas **0/10 células qualificadas pelo gate científico original**, pois referências não chegam em todos os oito casos. Isso não é um resultado negativo novo de precisão mista; tampouco constitui garantia de convergência. MP04 permanece PENDING, histórico de 7/10 auditados, falhas 20D e tentativas anteriores imutáveis. Aceita-se MP10 porque a campanha diagnóstica prospectiva completa foi cumprida, não porque MP04 passou. A recomendação de engenharia é investigar unresolved_row inicial, sem reduzir guardas ou promover motor.

## 4. Evidências e limites de integração

Todos os 12 ZIPs verificados individualmente por F9, SHA-256 e CRC.

| Evidência | Artifact | Bytes | SHA-256 |
|---|---:|---:|---|
| preflight | 17792027161 | 807 | `6b048674c6b7fcf432db0765e61bd6a898009c678e2ef1d2769236b2cc5b624d` |
| adversaries | 17792049127 | 909 | `789ab6bd33204caeeedb6ec61588c6dacff395e254bfdefd609fd3d746cf4d5b` |
| cell-n6-s0-u2 | 17792063929 | 4848 | `d3a2284a32893f5123f6d318d381c19e19bbf92da74bbf232cf82d7241dd70aa` |
| cell-n6-s17-u2 | 17792545898 | 4880 | `a661d97a1688953f633ecb625303fa1af3e7191f801066c9776235a6fd658661` |
| cell-n6-s9-u2 | 17792701732 | 4826 | `6f276eba6e9677867bf72f068446e229ec47db86e77002fc25ac3a64178d9dd1` |
| cell-n12-s0-u2 | 17792929476 | 5240 | `4a93ad5593d746f96150f04cccaf2c3f3bdbc6297f3b0d2def93e17d094aee63` |
| cell-n12-s17-u2 | 17793103699 | 5435 | `4430c611e2177e9bb88b725cba817e7f0471ee15f6d0be68f24a8df3b1fd811c` |
| cell-n12-s9-u2 | 17793326823 | 5242 | `7c74e68145b05c7e8ed98eec5448f6aa12a37e8f64d0df4adb7beffe6d3bad1d` |
| cell-n20-s0-u2 | 17796317399 | 5275 | `832c56f2372f96d5ae5b9683be83072f1e97d593b284d07b7d4c28915d0cf399` |
| cell-n20-s17-u2 | 17796546051 | 5224 | `939cbdd575e61be317615d609d4b5a7469f26ad4e623def71d05f31043bbd7ae` |
| cell-n20-s9-u2 | 17796862156 | 5612 | `af6f7e5fd272fe9e8db08611395ba1de1d214b2f922d90797256e32d0d141c07` |
| cell-n6-s0-u40 | 17797108081 | 19237 | `02ed0575cda32246d7e16b100b2449b04313e3375cd3b420c0e2f8e1f25754cc` |

Candidato fixa testemunhos completos em 20 caminhos, quatro novos F9 blobs `c45afd2a718592a670ff3414acb69bb779e408fd`, `5949b8ee55c4658ecdfc2ed9e9186037132528dc`, `7730d0a11dd511a572e0795b283399ba0da2713d`, `8fcf4955a1ec8dffb5b4c98ec2c30eade547c067`. Preservar em candidato e workflow pinado, não juntar testes privados sem dependências ao CI público. Não há código de produto novo a integrar neste MP10, apenas estado/handoff e conclusão aditiva na arquitetura, mantendo EPI.

## 4B. Checklist Apêndice E

| Item | Critério | Responsável | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato | F9 | Experimento privado; contrato público intacto | CONFORME |
| 2 | Status/diagnóstico/proveniência | F9 | Conservação e razões por estágio/teacher, observação de recursos nativos | CONFORME |
| 3 | Testes prévios | F9 | 68 offline, 34 coletados, 11 Node e 7 adversários reais | CONFORME |
| 4 | Confronto independente | F9 | 10/10 comparadores completos; 30 braços auditados, veredito original inconclusivo preservado | CONFORME |
| 5 | Ownership | F9 | Testemunhos isolados; nenhum produto EPI/MAX/stable alterado | CONFORME |
| 6 | CPython/Pyodide | F9 | Oráculo independente e Worker real software, escopo diagnóstico | CONFORME |
| 7 | Schema/migração | F9 | Sem novo schema ou rota pública | CONFORME |
| 8 | Evidências | F9 | 12 ZIPs verificados, 10 células e 7 adversários, 40 atualizações VANT reais | CONFORME |
| 9 | Experimental | F9 | Sem Automático, qualificação de GPU física ou afirmação temporal | CONFORME |
| 10 | Limitações | F9 | MP04 permanece PENDING; 0/10 qualificação de chegada; causas e medidas delimitadas | CONFORME |

## 5. Parecer independente

Parecer F9: accepted

Commit SHA auditado: 45a4e2cb2ed8489a07dd444a038cc59757bcc4a5.
Revisor independente: F9, distinto das frentes produtoras F6/F7.
Data (UTC): 2026-12-24.

Aceitar exclusivamente MP10 diagnóstico, atualizar estado sem alterar critérios ou registros anteriores, preservar falhas históricas e deixar MP04 pendente. A execução em adaptador software não permite inferir desempenho de GPU física, promoção pública ou Automático.
