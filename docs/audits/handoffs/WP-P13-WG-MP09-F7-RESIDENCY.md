# Handoff F9 — WP-P13-WG-MP09-F7-RESIDENCY

**Parecer:** accepted, exclusivamente otimização privada de residência e preparação de dados MP, no escopo de engenharia aprovado pelo coordenador em 24/12/2026, 15:22 BRT, escolha explícita «Aceitar otimização e avançar», após disposição independente das alternativas de evidência. F7 produtora, F9 independente. MP07 aceito antes de MP09. MP04 continua PENDING e inconclusivo; não se registra como concluído o caso científico original 20D do candidato MP09, não se atribui aceleração temporal/física nem se altera a stable, EPI, MAX, RPC/seleção pública ou Automático.

## 1. Identidades e escopo da evidência

Base V2 original `f8887cb22510973b2d849677f2db1c27a0cd99e1`; MP07 isolado `bd9e08a5a5c7d7c77fa20bb7d5fcc3d9f5ab2ed3`, árvore `a5d83bf454bbbc1cc3edba73d10f61e0aa30e7df`, manifesto `fe954f1ec2b0d531c1de79651ffe0321b46debe76626c6f9a34bae1fc628027b`. MP07 ciência funcional 20D completa documentada no handoff MP07 e run51614177544/artefato17782861840 SHA `4f4aebf0cf48e1542ea4fde0b23346beb638a0ab6af4b8d42bc870297aeabe05`: paridade independente Python/Rust/MP, 422 trabalhos nativos, 94.611 propostas, 28.880 avaliações f64 líquidas evitadas; 2/8 chegadas comuns, MP04 original inconclusivo.

| Papel | Commit isolado | Árvore | Manifesto SHA-256 |
|---|---|---|---|
| Baseline MP07 + testemunho F9 | `df0bd687f8d78e7b97648b28580d8f7df6012bbb` | `172e8d2004a79d7b185ffc77131a79e5ee2a6031` | `fe954f1ec2b0d531c1de79651ffe0321b46debe76626c6f9a34bae1fc628027b` |
| Candidato MP09 | `b1d229de8d479420008e9a84e4493883cea21f7d` | `28c6289d504938c6396948c227aff2c5f5fc2600` | `0aec92dae5fefade34bb545e7390cdbe2447c93892fcca89a2b5585028ca391b` |
| Diagnóstico pareado baseline | `2c501e8d9502032c74da71aa0190273459888b70` | `1f257fc0e8c804d54c997e6d3c0edfa9b284f4ef` | `fe954f1ec2b0d531c1de79651ffe0321b46debe76626c6f9a34bae1fc628027b` |
| Diagnóstico pareado candidato | `9e32cea4434f3f89bdd9fb02e4891d722da0b132` | `2b811e386aa4433a11e70605e20fcbcc11b179e2` | `0aec92dae5fefade34bb545e7390cdbe2447c93892fcca89a2b5585028ca391b` |

Todos os ativos dos quatro builds (48 únicos por build) verificados por byte/SHA em preflight e jobs efetivos, Chromium151.0.7922.34, adaptador de software. Os dois produtos são os mesmos entre campanha original e diagnóstico, conforme manifestos idênticos por papel. F9 consultou os quatro commits individualmente pela API: baseline original adicionou apenas os cinco testemunhos F9, candidato original adicionou os mesmos cinco, dois F7 e três documentos de estado/handoffs; cada diagnóstico posterior adicionou exclusivamente os quatro instrumentos F9 de diagnóstico, sem mudanças de produto. MP08 implementação excluída intencionalmente do experimento isolado; compor MP08+MP09 será verificado no MP10. Não reescrever a ciência MP04 ou incorporar arquivos isolados ao gate geral sem suas dependências.

| Dois arquivos F7 a integrar na main | SHA-256 | Blob |
|---|---|---|
| `web/worker/optimal_webgpu_mp_kernel.ts` | `13e4460020de96dba50401d90d1384f03596bab653196b7c8d6f6bce4228518d` | `1209373e4131106989f5cfa65d409da83d3dac79` |
| `tests/unit/f7/webgpu_mp_residency.test.ts` | `d8629b1eeb297e0746936cd1754a39cfd67b2b87ae1e9b1c50222bbc0b8b7867` | `0fced538a1478feded33ffd462adaa7c8e8fe27a` |

Workflows exatos, executados em main e checkout isolado: baseline SHA `50334469fe4f3dc95e5bcbd8191b1e7ad11323f03c6b3e7eb947c17835e34df6` blob `7ae8a55ad1ff25f26f434f1b3d675c62903dd72e`; candidato SHA `82c8571cfb6a6401ca1d612aef3c483ac5e9c8afcf63cd7e7b3a9e559d129e32` blob `30fc7cfd876864ce221e071c00f9861cd15df690`; diagnóstico pareado SHA `0c9c2e4c1507769f9600228c8b6242cddda0a709bb44f185b914d6c4699c84da` blob `bf3c3acf439952512c1e48f369c5d6a76813c6be`. Revisões F7 e F9 independentes de testemunhos, fonte e pins antes de disparo. O comando de aceite registrado do MP09 permaneceu e foi literalmente executado com sucesso no preflight candidato original e diagnóstico candidato: `python scripts/project_governance.py && npm --prefix web run typecheck && node --test tests/unit/f7/webgpu_mp_residency.test.ts tests/unit/f7/webgpu_mp_worker.test.ts tests/unit/f7/webgpu_mp20_guard.test.ts && npm --prefix web run build`. Verificação de release e TAP separados, 11/11 Node candidato, 6/6 baseline MP07, zero falhas/skips/todo; offline46/46 e 24 coletados na campanha original, offline57/57 e 25 coletados no diagnóstico. O gate suplementar original de célula20D ficou incompleto; isso não é apagado pelo comando literal de preflight bem sucedido.

## 2. Alteração e invariantes

F7 preserva shader MP07 6/12/20 byte a byte para o mesmo descriptor e exige finitude/limites, ordem de slots, custos/gradientes f64 e decisões, timeout privado original 10 s, cancelamento e fallback. Remove duas matrizes temporárias por linha e usa o buffer final intercalado f32 após validar cada linha; reutiliza alocação f32 de parâmetros entre construção da chave e transferência. A redução de alocação de preparação é estimativa estrutural, não pico medido de memória. `bindGroup` reutilizado apenas para identidade do pipeline/layout e recursos vinculados; invalida em substituição de pipeline/buffers, falha de readback, perda/cancelamento e fechamento. Teste de regressão MP07 antigo falha na expectativa de hit de cache, candidato passa; F7 apresentou 27 comparações exatas de bytes em 6/12/20 × sementes0/9/17 × 1/7/256 linhas e 35/35 testes locais ampliados, incluindo crescimento/contração e alterações de peso/graph/lifecycle; não são evidência GPU. F9 produziu observação nativa independente com WeakMap somente local, `setPipeline`/`setBindGroup`/dispatch, `writeBuffer`, `copyBufferToBuffer` e `getMappedRange`, reconciliando papéis/bytes e uploads anteriores ao binding; sem modificar chamadas, identidades, ordem ou resultado, sem expor objetos nativos. 12/12 mutações offline do gate F9, 11/11 do diagnóstico, além das suítes científicas originais intactas. Não se mede tempo em testemunho instrumentado.

## 3. Campanha original e falhas preservadas

Baseline [51623890267](https://github.com/kozttah/ControlLab_Web/actions/runs/51623890267) executou três braços MP-only, dois completos (6D/12D) e 20D falhou com recibo sanitizado contendo somente rc1/roster válido. Candidato [51623973924](https://github.com/kozttah/ControlLab_Web/actions/runs/51623973924) executou três casos de referência tripla, 6D/12D completos com paridade histórica e original, sete adversários MP03 completos; 20D original candidato falhou (`Error`, `mp04_browser.py:160`, `page.evaluate` anterior ao retorno do Worker), Python e Rust dessa mesma célula auditados critérios verdadeiros, 94.611 propostas, 2/8 chegadas, histórico de comparação candidato MP ausente. O erro pré-retorno não distingue timeout externo de 30 min do observador, erro do Worker ou outra falha de navegador; não há diagnóstico nativo do erro original. Nenhuma das duas falhas prova regressão do produto, nem foi escondida. As três células de perfil são congeladas s0/u2, 1.536/96 pontos, 96 holdout, 8 trajetórias, custo unitário/caixa/GN off/14×14, mesmas sementes e limites. MP04 permanece inconclusivo por chegada comum mesmo nos casos completos. Em 6D/12D resultados científicos e históricos íntegros, respectivamente 2/8 e 0/8 chegadas de todos os braços.

## 4. Diagnóstico pareado autorizado e resultado de engenharia

[51634124043](https://github.com/kozttah/ControlLab_Web/actions/runs/51634124043), quatro jobs success: baseline preflight159600460046, candidato preflight159600460438, candidato diagnóstico159601217049, baseline diagnóstico159601356311. Exatamente uma execução privada MP-only por papel, mesmas cargas/fontes de produto e deadlines, sem repetir de forma redundante as referências f64 já observadas. Diagnóstico acrescentou somente registro de estágio/categoria ao rejeitar na origem da promessa JS e leitura após falha, sem heartbeat ou novo prazo; captura tipada de contadores antes das guardas e flags de auditoria, preserva integralmente as 21 asserções de aquisição e duas originais do baseline. Ambos concluíram no prazo existente: flags `acquired`, `normalized`, `audited`, `historical_parity`, `native_gate`, `projection_ready`, `receipt_written` verdadeiros; `original_full_criteria=true` no significado **MP-only original** e `mp09_accepted=false`, `mp04_accepted=false` no recibo. A causa original **não foi reproduzida nem determinada**, portanto nenhuma afirmação causal. No 20D par, 1 módulo/pipeline fulfilled, zero rejeição, compilação vazia, 422 submissões/dispatch/map/read/readbacks, 4 buffers criados/destruídos, 1 device destruído, zero scope errors/perda/injeções, nenhum fallback de transporte (422 tickets `none`), 94.611 linhas nativas, 4.348/40.269/21.114 replays vencedor/linha/grupo, 28.880 avaliações f64 evitadas, paridade histórica MP07 confirmada. Os três perfis têm **6/6 hashes de projeções determinísticas idênticos entre baseline e candidato** (`critic`, `native`, `provenance`, `trace` JSON canônico completo sem timestamp gzip, `validation`, `vi_history`): 18/18 no total. Não se confunde hash com assertiva de convergência universal.

| Perfil | Antes→depois criações de binding nativas | Reusos candidato | Submissões/readbacks cada | Linhas nativas | Upload / download cada (B) | Model uploads/reuso | Pipeline criação/reuso | Pico buffers cada (B) | Redução de criações |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 6D s0/u2 | 76→1 | 75 | 76/76 | 29.472 | 948.920 / 1.650.432 | 3/73 | 1/75 | 96.064 | 98,684% |
| 12D s0/u2 | 252→1 | 251 | 252/252 | 56.352 | 3.616.212 / 4.508.160 | 3/249 | 1/251 | 81.188 | 99,603% |
| 20D s0/u2 | 422→1 | 421 | 422/422 | 94.611 | 10.610.692 / 10.596.432 | 3/419 | 1/421 | 135.012 | 99,763% |

Em cada par todos os contadores comuns do kernel e observados nativos são exatamente iguais, com exceção de criação/primeiro uso/reuso de binding; 750→3 criações reais (99,6% menos), 747 reusos totais, sem reduzir proposals, avaliações, atualizações, chamadas de submissão/leitura ou transferências. Sem contadores de uso inválido, recursos desconhecidos ou erros. **Não é um fator de aceleração 250×**; é redução mensurada de uma classe de chamadas nativas, não tempo nem memória global. Os sete adversários MP03 originais foram aprovados na campanha candidato e o positivo 6D reproduziu 76 trabalhos, 29.472 propostas, 1.387 líquidos evitados, deltas W max/RMS zero, bytes e pico iguais a MP03. Testes de perda/corrupção/recurso/timeout, cancelamento+retry e recusa pública preservados.

Disposição do coordenador: após conhecer as duas falhas originais e resultado pareado, escolha explícita pela alternativa de **aceitar otimização de engenharia e avançar**, não reclassificar o gate científico completo candidato20D como passado. Base desta decisão: três pares reais MP exatos (incluindo trace científico canônico completo), ciência MP07 20D completa anterior, referências f64 do candidato20D observadas separadamente e oráculo MP-only independente em ambos os produtos, sem reduzir nenhum workload ou tolerância. F9 não combina referências separadas para simular a passagem do comparador triplo original; essa comparação continua incompleta. A disposição autoriza apenas aceitar os dois blobs F7 para MP09. MP04 permanece PENDING, MP10 deverá medir composição de forma independente; nenhuma promoção pública ou física.

## 4A. Rastreabilidade e escopo de integração

Todos os ZIPs a seguir baixados independentemente por F9, CRC de cada membro e SHA remoto conferidos, logs/traços privados não publicados:

| Run / evidência | Artifact | Bytes | SHA-256 ZIP |
|---|---:|---:|---|
| 51623890267 baseline preflight | 17782504932 | 797 | `efdf137dff103f473db3f566bfa6d001dc977312f129b3c7f5a6409e779f99de` |
| baseline 6D | 17783992570 | 1.256 | `57aafb58a70b27f5c3dd489fec8eaced2117502ff771226b3bd736116ecff4ca` |
| baseline 12D | 17784658188 | 1.258 | `944325f630d59a9be2a6f93542b24a02810c7e2bd177942cc5cce2d48678796e` |
| baseline 20D **falhou** | 17784944098 | 253 | `94d827e81b27bb9df80891e032f598cdc411e53cd2adfe136bd02c16185eba0d` |
| 51623973924 candidato preflight | 17784135574 | 794 | `df0b0daaf60c4a7e0c970f7f2cdcb43d95cf4fc9312fa6ddaafab7f174b472f7` |
| candidato 6D | 17783308545 | 4.084 | `69c3753294f390b1d893b49fa02a000a91f17573f1da2fb224e8872ee9dc9b25` |
| candidato 12D | 17784817263 | 4.360 | `824313f583ff01500957570efc9f3017a9f4ca1fe3fa1308179ba914b7cf7ce9` |
| candidato 20D **incompleto** | 17785904190 | 2.176 | `b13e27ddc1dc830c324514dfb99719ad68fdf3b155207f2fbfd7204a1470adb8` |
| sete adversários candidato | 17784435832 | 907 | `872669858ebde890e006a3b36987d70d49dde802fe30753b294bf1122e7da444` |
| 51634124043 baseline diagnóstico preflight | 17788650276 | 806 | `5e69ce5e38d597dcca5d523c659dd66f888e2d12bc344b92709305f91c4e86a3` |
| candidato diagnóstico preflight | 17787643668 | 804 | `8e0831287556da60c4aa0b60edce3e02af5966cf4bba0c2073a2fa384cfa7b1a` |
| baseline diagnóstico 20D | 17790036790 | 2.464 | `8105492566ad0f188dd2b372ef1bf733d4202d560517af44e035082bcbe09905` |
| candidato diagnóstico 20D | 17790011244 | 2.489 | `439e308ca4bb5e840907f140172b2d813d203f3bd95e6534e86e800269856f00` |

Testemunhos F9 isolados, preservados nos commits pinados e workflows históricos. Para integração funcional na main, somente dois blobs F7, documentação/estado autorizados e este parecer. Não migrar isoladamente os testes `tests/wasm/` e `tests/oracles/` pinados, pois o CI público D/G coleta suítes automaticamente, e os instrumentos dependem dos demais arquivos V2, manifests e contexto privado/opt-in. Para MP10, reutilizar, em candidato F9 isolado, a pilha completa pinada e os cinco arquivos MP09 abaixo, com novo observer; as quatro provas diagnósticas ficam congeladas para reprodução histórica e não devem entrar na matriz MP10 regular.

| Testemunho F9 original (em baseline/candidato pinados) | Blob |
|---|---|
| `tests/wasm/test_webgpu_mp09_residency.py` | `bde8326dfa5fc0d0e80ef64c5e086de32a745c37` |
| `tests/oracles/test_webgpu_mp09_residency_gate.py` | `632d38fd8af14c77afd6fd8bdf6bc4848aca0221` |
| `tests/performance/webgpu_product/mp09_baseline.json` | `148f6b5136fc24f5125676709932afd7fa8e335b` |
| `tests/performance/webgpu_product/mp09_browser.py` | `1373f7d691c2241c36ecda1f35916895056f12ba` |
| `tests/performance/webgpu_product/mp09_residency.js` | `9bfaec9cdd2bbc92194944df6a6c82dd4c2edf75` |
| `tests/oracles/test_webgpu_mp09_20d_diagnostic.py` (adendo) | `e177a3508f8d5ed36a5f0d83f418e7bde69e58f4` |
| `tests/wasm/test_webgpu_mp09_baseline_20d_diagnostic.py` (adendo) | `94cf0a642f94db927bfc2a3e063fbd789ee4f70d` |
| `tests/performance/webgpu_product/mp09_20d_capture.py` (adendo) | `97bb6a56b2e23a75ab8f93562b6df42d19dbefef` |
| `tests/performance/webgpu_product/mp09_20d_sanitize.py` (adendo) | `0a324a18f510af8a74c12591cc2f833ef308daf9` |

## 4B. Checklist Apêndice E

| Item | Critério | Responsável | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato | F7/F9 | MP privado, nenhuma exposição, contrato original intacto | CONFORME |
| 2 | Status/diagnóstico/proveniência | F7/F9 | Observação real de bindings/bytes/transferências e controle de cache, contadores reconciliados, falhas preservadas | CONFORME |
| 3 | Testes prévios | F7/F9 | Gate literal Node 11/11 e offline46/57, mutações, 27 bytes exatos e sete adversários reais | CONFORME |
| 4 | Confronto independente | F9 | 18/18 digests antes/depois, 6/12 comparação tripla, 20D escopo MP-only + MP07 anterior e refs separadas autorizado; não novo comparador triplo completo | CONFORME |
| 5 | Ownership | F7/F9 | Dois blobs F7 isolados, provas F9 pinadas, EPI/MAX/stable intocados | CONFORME |
| 6 | CPython/Pyodide | F7/F9 | Oráculo independente e Worker real software; escopo engenharia | CONFORME |
| 7 | Schema/migração | F7/F9 | Sem novo schema/persistência ou rota pública | CONFORME |
| 8 | Evidências | F9 | 13 ZIPs exatos, 3 pares reais, 2 falhas 20D históricas, sem afirmação temporal/física | CONFORME |
| 9 | Experimental | F7/F9 | Privado, nenhum Automático ou promoção | CONFORME |
| 10 | Limitações | F9 | MP04 gate original pendente, causa falhas desconhecida, composição e ciência MP10 independentes | CONFORME |

## 5. Parecer independente

Parecer F9: accepted

Commit SHA auditado: b1d229de8d479420008e9a84e4493883cea21f7d.
Revisor independente: F9, distinto da frente produtora F7.
Data (UTC): 2026-12-24.

O diagnóstico posterior `9e32cea4434f3f89bdd9fb02e4891d722da0b132` conserva exatamente o produto do commit auditado. Aceitar somente a otimização dos dois blobs F7 no escopo prospectivo de engenharia escolhido pelo coordenador, não como aceite de comparação científica integral20D ou MP04. O Maestro atualiza o registro e integra sem mudanças às fases/gates anteriores; MP10 diagnóstico subsequente exige resultados independentes da composição.
