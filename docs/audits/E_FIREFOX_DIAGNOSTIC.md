# Diagnóstico Firefox E — execução isolada com instrumentação

Run 50992509444, job 157426168738, dispatch `de8bc3601750b4e637969d7c9fe7c848f9a6749e`. Base produto `a3512813ef43fd46dde7b71eb107f0d63042484b`, patch experimental exclusivo do teste `ff4384978a728b94d0abaf481d20444f7e6dde04cf000f4c47b35e1eb8b279c0`, pós-imagem `c9aca012f5af5d035a37b5e24a528ff25ff937488e4d41e7b0560139088febe1`. Artefato 17519907976, ZIP 120364 bytes, SHA-256 `3b62144912aeddfd4296920472b9f1f3b8250cf9757f70537021c7eac5cca081`; integridade ZIP e JUnit examinadas. Quatro ativos build oficial conferiram com pins externos; hashes em JSON anexo.

## Antecedente e resultado

No run padrão 50973883438, tentativa 1, o segundo download de configuração a 390 px falhou por timeout de 30 s; tentativa 2, job 157392636634, 1180 e 390 px falharam no primeiro prepare, `wait_for_function` 45 s. As demais sete verificações da segunda tentativa passaram (incl. D/G); não se reclassifica esse run. O diagnóstico manual congelou a mesma base e preservou asserts/limites, repetiu Chromium E (125 casos, 1 warning), atualização Firefox SW (1 caso) e os dois casos analíticos Firefox instrumentados (2 casos, 5 deselecionados); JUnits sem skips/falhas/erros nos casos executados. MIMO Firefox posterior não integra este diagnóstico.

| Métrica de observação (ms, relógio host) | 1180 | 390 |
|---|---:|---:|
| init enviado → init_ok | 23593 | 23496 |
| primeiro click prepare → envio RPC | 22602 | 22598 |
| primeiro envio RPC → resposta | 2693 | 2682 |
| primeiro click prepare → resposta | 25295 | 25280 |
| export RPC 1 / 2 | 144 / 33 |147 / 37 |
| espera download 1 / 2 |239 / 53|239 / 51|
| import RPC |36|37|
| goto → bench complete |29202|29189|

Ambas as larguras: 129 eventos, 58 do TAP, sem truncamento; 17 RPCs enviados e respondidos (11 success, 1 warning, 3 inconclusive e 2 falhas tipadas deliberadas VALIDATION_ERROR e RESOURCE_LIMIT). Dois downloads e import observados e as assertions de conteúdo originais passaram. Nove respostas de ativos HTTP 200 por largura, sem eventos observados de requestfailed/pageerror/Worker error/init_error. 47 marcadores de console warning/error, sem texto retido; não implicam defeito. Os dois primeiros prepares aguardaram o init nessa execução bem-sucedida. Não há trace do ponto anterior de falha, portanto isso não identifica causa nem prova que o timeout anterior ocorreu no init do Worker. Não houve reprodução da falha. Instrumentação e condições do runner podem modificar tempos; sem inferência de desempenho, garantia de estabilidade da CI, aceite padrão E/A–G, qualificação de Auto ou publicação. Não fazer novo retry cego; manter os resultados anteriores.
