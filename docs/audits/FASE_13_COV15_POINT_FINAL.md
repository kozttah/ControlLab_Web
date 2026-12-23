# Fase 13 COV15 — Alvo pontual com LQR: evidência funcional e campanha Current9 V6

**Parecer F9 independente — 23/12/2026.** Este relatório consolida três execuções distintas, preservando os resultados históricos e sem declarar encerramento do COV15 nem seleção automática. Produto comum: `5223f290a2a78944405c8a00132de406ae41ac83`, árvore `08183de5b8ed93a47098e9102446f4fdb9db4c3f`; manifesto SHA-256 `712680b0ab47127e40e25a6241c4d44e8bcc6414a7816374b238280e6ee14361` (48 ativos únicos). Não se trata de alteração do produto.

## 1. Anel acoplado de 20 estados e quatro entradas — reteste científico

Run [51220346722](https://github.com/kozttah/ControlLab_Web/actions/runs/51220346722), tentativa 1, head main `6dac19b9eeae94633b4c3d93f2484c180232226b`, concluído com sucesso. Candidato `f8acb5d6b105f39296e3538b647f4a9bfa5b9f21`, árvore `3220438491db824055e7712f4b80ec11dc29e629`, pai original `0f4d0b963fd2bb1914bffb8fe6a46c9194cef657`, árvore `62fdafd49c444f3188f6c69d6cef0ef7daee1213`. O pin histórico irmão `daf4873067366a3b276d1f66e6996e16603c8f57`, árvore `94e6cdd9f2604f21d8a9bf1d856f3bd19089936e`, foi conferido pela reconstrução de árvore sem escrita. O helper preserva os testes originais, DTO, critério de parada numérico e comparador. Alteração exclusivamente de limite externo: 120.000 ms para 900.000 ms no treino dos dois motores, permanecendo 120.000 ms em prepare.

Artefato 17617695328, ZIP de 4.342 bytes, SHA-256 `516bd1a60cc64e7669431637f6c7fe6be17a8600507f0743d6ea1ea6a3f25d77` igual ao digest GitHub; somente receipt.json e release-manifest.json, CRC verificados. Receipt SHA-256 `6141ad8736e20459fa1317d65182995330e589594f0bd0b1840e657cfbb23461`; esquema estrito, pins e toda a sequência de checkpoints reconstruídos independentemente a partir do fonte.

| Configuração VI harmônica 20D4 (alvo pontual LQR) | Etapa inicial / valor terminal | Marcadores | RPCs OK | Resultado |
|---|---|---:|---:|---|
| Treino conjunto | Quadrática / quadrático | 74 | 4 | PASS |
| Treino conjunto | Quadrática / zero | 74 | 4 | PASS |
| Treino conjunto | Unitária / zero | 74 | 4 | PASS |
| Refinamento com crítico congelado | Quadrática / quadrático | 86 | 6 | PASS |

**4/4, 18 RPCs reais.** Comparação de envelopes, comprovação da execução principal Rust simultânea ao terminal, pesos, histórico, diagnóstico, ação e identidade dos snapshots congelados passaram nas tolerâncias do teste. Não é resultado de desempenho, nem de qualidade de controle universal.

Histórico separado: run 51189959298 teve 23/27 casos aprovados (1 offline, 16 de execução suportada e 6 recusas tipadas no 20D8 pela limitação de trimagem; quatro VI 20D4 falharam). Run 51209462209 identificou timeout externo de 120.000 ms em Python nos quatro, sem demonstrar divergência numérica. Os quatro novos PASS suprem o reteste funcional, sem reescrever o resultado histórico, e as seis recusas 20D8 permanecem recusas, não suporte novo.

## 2. Current9 V6 — verificação funcional anterior à medição

Run [51219526474](https://github.com/kozttah/ControlLab_Web/actions/runs/51219526474), sucesso, head 24a5dcf (tentativa 1). Candidato `8936518743dafa0525017647e3e88e8e3d97c7c4`, árvore `3464f55a8d61c7fabc8c7f1c773ee8f8324a82d0`, produto e manifesto acima. Artefato 17614939991, ZIP 640 bytes, SHA-256 `52f486c42b1aeadbe703c69e1f15853b1ac541fe40978e60b0e2e0c0a4381bdd`; único receipt.json SHA-256 `256a36001559185218b153e46d8057d03845bffe5d6f17d5179b65ff0df6633f` (conforme parecer funcional anterior).

Verificação funcional F9 anterior: **9/9 perfis, 23 RPCs reais**, com os dois grids (solve + rollout por token próprio), VI nas duas configurações GN (crítico apenas), refit R+B (precursor Python + braços de ator), GPI convencional GN ligado/desligado e direta B1/B5. Identidades exatas por braço e comparação intermotor com tolerâncias mantidas; ações discretas/switches exatos, ação contínua do LQR e trajetórias comparadas numericamente. Sem medição, sem promoção.

## 3. Current9 V6 — 45 pares aquecidos no Worker real

Run [51225621957](https://github.com/kozttah/ControlLab_Web/actions/runs/51225621957), tentativa 1, head main `9930311bce0fe8072ef4517ce77a9a8b2da6557d`, sucesso. Mesmo candidato e manifesto da seção 2, funcional CI referente ao produto 51111163673, Chromium 151.0.7922.34, wrapper `.github/workflows/cov15-point-current9-v6-full45.yml`, SHA-256 previamente revisado `261af31f7f25611bcd74df3bd6582f1594922b24cfd9a9caa350c810ca4548d9`. Plugin observador SHA-256 `ec9ccae1b8b1fadb6a1f18550967b18d728fb6e7e05f06333cdacdc21246a7ff`.

Artefato 17618282538, ZIP 8.220 bytes, SHA-256 `0b2e7ef768ff08088cbe4ca982325dc4e1fea0f831e871188d678b89df869867`, idêntico ao digest GitHub. Cinco membros exatos, CRC verificados: checkpoint.json (SHA-256 `8f1682debf02393e562d5e79265e05e558f45b921f9b7ec96358bf3969e5a9d3`), success/receipt-sanitized.json (SHA-256 `ce71711f72305832bd6ab85f15b7495f6d80cf502810342c38bdb3f77c5bb394`, vinculado por COMPLETE.json), success/COMPLETE.json, success/release-manifest.json e success/pin.json. Lock SHA-256 `396b9f3822e15700c86184069430c63b5182434f2a849830da79cf5d25abe17e`, manifesto dos registros SHA-256 `d9ce1d109edf7fb751f52535846754787ddcb0fc394f6a59ee4f215e71a18df2`. Esquema sem chaves duplicadas, pins exatos, seis comandos e três fases de pytest aprovados. A marca timing_evidence=false refere-se somente ao checkpoint diagnóstico; a subpasta success contém a medição efetiva, após verificação.

Protocolo: nove perfis, um par de aquecimento seguido de cinco pares medidos por perfil, ordem Python/Rust nos ímpares e Rust/Python nos pares. Primário medido com performance.now no host em torno de app.client.execute, em segundos; não é tempo puro do kernel. Grid: solve somente; rollout auxiliar usa o token do próprio braço e é validado fora do tempo. VI harmônica: ajuste do crítico apenas. Refit R+B: ator apenas, crítico precursor Python congelado fora do tempo. GPI convencional e direta: treino conjunto com diagnóstico embarcado. O produtor e o verificador revisados exigem cronologia de 134 registros privados: 108 RPCs primárias (incluindo aquecimentos), 24 rollouts auxiliares e dois precursores congelados, IDs únicos, sem sobreposição, requests exatos, ciência por par, verificações antes de COMPLETE e replay posterior, todos concluídos. A revisão independente do artefato sanitizado recomputou as 45 razões e as medidas de dispersão; não reabriu os registros privados. A verificação dos 48 ativos servidos e duas verificações do produto constam das asserções executadas com sucesso.

Ganho = tempo Python / tempo híbrido Rust; IQR = terceira menos primeira quartila, para cinco valores ordenados (índices 3 e 1, base zero). Medianas dos tempos por motor são descritivas e não substituem mediana dos ganhos pareados.

| Perfil | Python med. (s) | Rust med. (s) | Ganho mediano | IQR | Mín–máx | Vitórias Rust | Pares >1,5× |
|---|---:|---:|---:|---:|---:|---:|---:|
| Malha uniforme 1D | 0,0747 | 0,0908 | 0,823920 | 0,037428 | 0,740196–0,921081 | 0/5 | 0/5 |
| Malha adaptativa local 2D | 0,7841 | 0,8077 | 0,974650 | 0,006719 | 0,958550–0,983438 | 0/5 | 0/5 |
| VI, crítico sem GN | 2,4546 | 0,3159 | 7,714783 | 0,341895 | 7,268480–7,971307 | 5/5 | 5/5 |
| VI, crítico com GN | 3,7685 | 2,1766 | 1,731416 | 0,009763 | 1,720915–1,738447 | 5/5 | 5/5 |
| Refit ator R+B | 1,4947 | 0,8823 | 1,697685 | 0,014220 | 1,688927–1,710832 | 5/5 | 5/5 |
| GPI convencional sem GN | 0,3542 | 0,3485 | 1,014680 | 0,009153 | 0,936789–1,021025 | 4/5 | 0/5 |
| GPI convencional com GN | 0,7485 | 0,7705 | 0,972875 | 0,010602 | 0,934663–0,984973 | 0/5 | 0/5 |
| GPI direta B1 | 0,3203 | 0,2077 | 1,542610 | 0,004419 | 1,539606–1,547343 | 5/5 | 5/5 |
| GPI direta B5 | 1,0935 | 0,3596 | 3,037295 | 0,012722 | 2,820480–3,054951 | 5/5 | 5/5 |

29/45 vitórias Rust, 25/45 razões estritamente superiores a 1,5×; cinco de nove perfis têm mediana >1,5× e todos os respectivos cinco pares acima desse limiar; dois perfis têm mediana ≥3×; nenhum ≥10×. A malha adaptativa tem política convergida, mas parada de refinamento refinement_limit, status partial/inconclusive, conforme especificação original. Não se certifica tolerância adaptativa final. As razões não constituem comparação pareada histórica, nem transferência para outros perfis.

### Composição e atribuição

Nos 45 pares medidos, validei independentemente contadores inteiros não-negativos e trabalho efetivo Rust do método principal **e do terminal** (não só rust_terminal_rows): advance/Howard na malha; VI e domínio RK4 no crítico e no teacher/ator; MLP forward/VJP e RK4 no GPI; forward e domínio no crítico fixo, adjuntos salvos e VJP no ator direto. A malha usa estágios separados transport/Howard e terminal_evaluation; VI/GPI/refit/direta têm contadores terminais no mesmo estágio principal. Diagnóstico dos treinos conjuntos/refit permanece Python, sem contagem Rust. A comparação científica no runner mantém pesos, históricos, validação, diagnóstico, limites, baterias e trajetórias; aproximação não implica certificado de controle global.

A VI com GN conserva python_scalar_gn_rows (o host ainda faz trabalho relevante); GPI-GN conserva processamento/ajuste de crítico no host e evidencia RK4 batelado para GN, não solução GN integralmente nativa. Counters de bridge são do subconjunto instrumentado, não contabilização exaustiva do custo de preparação/conversão. Os tempos subsegundo e a fixture curta tornam particularmente importante não extrapolar os ganhos.

## 4. Limites e disposição

No Current9 V6 full45, partida fria e memória são **NE (não executadas)**, campos cold_start=memory=not_run; não há teste Auto. Isso não é igual à tentativa distinta de medir memória R3, run 51216401740: execução do job com sucesso administrativo, primeiro braço Python falhou medição; resultado de memória **ND (não demonstrado)**, sem RSS/PSS válido. O teste anterior 51187939026 também não forneceu RSS/PSS válido. Não há qualificação de consumo de memória nem promoção automática; não se autoriza relaxar os critérios retrospectivamente.

**F9: PASS funcional das quatro VI 20D4 e dos nove Current9, PASS da campanha aquecida 45/45 para evidência de desempenho estritamente nos perfis e métricas descritos.** Para Automático: os cinco perfis com ganho consistente >1,5× apenas preenchem o componente temporal do critério; os outros quatro não o preenchem. Nenhum perfil é promovido por este relatório, pois não se demonstrou memória aceitável/Auto e não se encerrou o gate global. COV15 permanece pendente de decisão e verificações restantes; não há novo aceite normativo, mudança de PROJECT_STATE, stable ou preview. Preservam-se todos os aceites e medições históricos.
