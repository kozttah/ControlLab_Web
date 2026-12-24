# Handoff F9 — WP-P13-WG-MP07-F7-COMPILE

**Parecer:** accepted, exclusivamente reparo funcional privado do shader de VI harmônica critic-only 20D/8 entradas em precisão mista, sob adaptador de software do Chromium, com proteção científica e prazo original. Frente F7 produtora, F9 independente. MP03 aceito previamente. MP04 continua PENDING e inconclusivo; nenhuma qualificação física, ganho temporal, alteração pública, Automático, stable ou EPI.

## 1. Identidade e gate

Referência V2 imutável `f8887cb22510973b2d849677f2db1c27a0cd99e1`, árvore `5e0daf0623641cd845a5e86a1e4ca22879ac7569`. Candidato isolado `bd9e08a5a5c7d7c77fa20bb7d5fcc3d9f5ab2ed3`, árvore `a5d83bf454bbbc1cc3edba73d10f61e0aa30e7df`. O commit candidato, consultado independentemente na API GitHub, contém exatamente os sete caminhos: dois arquivos F7, dois testemunhos F9 novos e três documentos do planejamento MP07–MP10; nenhuma alteração no produto MP08 compõe este teste isolado. Os nove arquivos do testemunho original V2 e testemunho adversarial MP03 são pinados no workflow. Documentos de planejamento têm os SHA-256 `0674250a8c125597190c348b29f5090d06c68b00ed27ef0a3f33452b12392766` (estado 373/410), `61bbc4dc8342007e2ba868599c9f624066771b8e2abac473cb118e4dddca9f5b` (arquitetura) e `c91d3fe1424fab219a1ddcac0b955e4cf9e63203469a73b8757b9dca707ab0c0` (auditoria negativa imutável).

| Arquivo | SHA-256 | Blob |
|---|---|---|
| `web/worker/optimal_webgpu_mp_kernel.ts` | `e5032827ee1ba105ac3fcbd4c2270a95ec716e64b6bf02e03ac32863549c592b` | `6e98b0a701e8098fd6a7176bd7ccd12f452f3a76` |
| `tests/unit/f7/webgpu_mp20_guard.test.ts` | `c20bac876ec9d7155516b93df196714077fd37578811a5d6700317b06898b36d` | `298748a4f04845698ce86639c6d8d2300b5a98b2` |
| `tests/wasm/test_webgpu_mp07_compile.py` (F9) | `4fd768eaa6e04e9c0cbbfadada9c4e27be3fa4244cd36fc906a89fde29ac4b91` | `00b75d37f0a1fdb091200b4fcae1398228aa1470` |
| `tests/oracles/test_webgpu_mp07_compile_gate.py` (F9) | `7b2fdc2a57d6d4bb88d9bfa9c5f856a33427ac54b9909535959f813fbadb0d33` | `b05a0cb367dd3c9de4a75a85ba65c3bd6ec0b57a` |

Workflow pinado SHA256 `5c9dc2b6292705006bf9172003fcbb96baaa1b7916127c643fba0c46b429bb02`, blob `23b38d54483c9839d05ab315c456e2b2339575ec`. [Run 51614177544](https://github.com/kozttah/ControlLab_Web/actions/runs/51614177544), tentativa 1, três jobs `success`: preflight159533631507, adversários159535171890 e célula159535171922. Gate literal registrado executado: `python scripts/project_governance.py && npm --prefix web run typecheck && node --test tests/unit/f7/webgpu_mp20_guard.test.ts tests/unit/f7/webgpu_mp_worker.test.ts && npm --prefix web run build`, além de verificação de release; TAP 6/6, zero falhas/skip/todo; 34/34 testes offline (21 originais +13 mutações do gate MP07), 18 casos coletados (17 originais +1 engenharia). Ressalta-se que os 10 casos MP04 não foram reexecutados aqui: apenas o registrado `n20-s0-u2` com três braços e sete adversários. Os três jobs verificaram identidade do produto e manifesto SHA256 `fe954f1ec2b0d531c1de79651ffe0321b46debe76626c6f9a34bae1fc628027b` (48 ativos exatos), Chromium `151.0.7922.34`, adaptador de software. Nenhuma evidência de hardware físico.

F9 baixou independentemente os três ZIPs, conferiu CRC de todos os membros e SHA-256 remoto coincidente:

| Artefato | Bytes | SHA-256 ZIP |
|---|---:|---|
| 17780112117 preflight | 794 | `a14f4bd73fb0da6372cb7b8157fcb76d1f5529864c4e249f5ef1e8f6c3079184` |
| 17780515441 adversários | 908 | `dcd031132568bfe8683bd1e2e93754ffaeadf6e33b6dde0b4b7dd92512e5d8bc` |
| 17782861840 célula20D | 3.391 | `4f4aebf0cf48e1542ea4fde0b23346beb638a0ab6af4b8d42bc870297aeabe05` |

Resumo da célula SHA `7cca1f2963d8b904a52ee84bc20c095088f2ef6cd96dbca135f54352b8c55723`, status SHA `456fe1440728286b088ee33c0b4868727f8be680ed0d5093bce8b2648b14cb78`; `summary_valid=true`, `engineering_gate=true`, JUnit roster válido/pass, `mp04_accepted=false` e `physical_performance=false`. Estado original do comparador científico `inconclusive`. A F9 valida o recibo e os passos do gate, não expõe logs, traces, dados de amostra ou pesos brutos.

## 2. Defeito isolado e correção

MP04 full run51600922559, célula n20-s0-u2 artifact17775989206, falhou na aquisição MP, embora as referências tenham sido auditadas. Diagnóstico isolado run51609683208 artifact17777723402, SHA `575e920f9fc799aec2baee69703c9f62bdf44996129deba41609f897a51e3727`: um pipeline não ficou disponível no prazo privado original de 10 s, uma rejeição da promessa e informação de compilação indisponível após teardown, sem buffers/despachos/readbacks. Primeiro grupo timeout, 421 recusas posteriores device_lost por sessão parada (zero eventos nativos de perda); todas 94.611 propostas em 422 grupos reavaliadas integralmente em f64. Não se atribui rejeição sintática ao compilador.

F7 restringiu o reparo ao flow WGSL de 20D: cada RHS original em ordem idêntica, teste de finitude de cada nó intermediário, flag unsigned sticky de invalidez e substituição finita somente no ramo inválido, com resultado rejeitado ao final se qualquer nó inválido. Para valores válidos preserva exatamente o valor, inclusive zero com sinal. Early exits 251→1, fonte 18.554→32.615 caracteres; não afirma redução de IR ou latência não medida. Outros perfis 6/12D shader byte a byte inalterado. Restante RK4, MLP, composição, máscaras, desempates, guardas f64, fallback, alocação, prazo 10 s, cancelamento e limpeza inalterados. Regressão Node falha na fonte antiga, nova cobre opcode/finitude intermediária mesmo se saídas posteriores forem finitas, valores inválidos e ordem. A evidência de reparo é o Worker real positivo abaixo, não a simulação CPU nem qualquer alteração de limiar.

## 3. Célula n20-s0-u2 no Worker real

Custo unitário, caixa, GN off, 1.536 pontos,96 validação,96 holdout independente, oito trajetórias, 14×14 critic, seed0, duas atualizações. Os cinco hashes congelados coincidem com o registro V2; os três braços auditados (Python f64, Rust f64, MP privado) têm três checkpoints e cinco teachers. A F9 observa frames e API nativa real, faz confronto independente das posições originais e não só vencedores. O testemunho novo invoca o MP04 original sem mudar código, critérios, amostras ou asserções; interpreta separadamente somente a asserção final da conclusão original, exige critérios individuais verdadeiros, trabalho MP nativo e saldo líquido positivo, paridade de checkpoints/regressões/contagem, condições trajetória/permanência/violação e custo/chegada quando referência chegou, mesmos resultados chegada/não chegada. O gate MP04 original continua negativo quando alguma referência não chega.

| Métrica | Python f64 | Rust f64 | MP |
|---|---:|---:|---:|
| Propostas | 94.611 | 94.611 | 94.611 |
| Seleções (ordinais iguais) | 9.462 | 9.462 | 9.462 |
| Replays vencedor / linha / grupo MP | N/A | N/A | 4.348 / 40.269 / 21.114 |
| Líquido f64 evitadas | N/A | N/A | **28.880 (30,525%)** |
| Submissões / leituras nativas MP | 0 / 0 | 0 / 0 | 422 / 422 |
| Linhas nativas observadas MP | 0 | 0 | 94.611 |
| Chegadas | 2/8 | 2/8 | 2/8 |
| Máximo erro score do oráculo f64 | 4,44e-16 | 4,44e-16 | 3,33e-16 |
| Regret máximo / RMS | 0 / 0 | 0 / 0 | 0 / 0 |

Todos os critérios de teacher individuais são verdadeiros. Nenhuma diferença de máscaras efetivas ou sugeridas, nenhum caso desprotegido. 422 dispatch/map/read correspondem às 422 submissões e 422 readbacks aceitos, 1 pipeline fulfilled/0 rejected e compilação vazia exigida pelo `acquire` original sem alterar deadline, 4 buffers criados e destruídos,1 device destruído, zero scope errors/perda/injeção/pyproxy ativo, picos de buffers sob guarda original. O saldo positivo não é ganho temporal: antes 20D zero native e sem razão de aceleração defensável. A referência f64 de cada motor mantém exatamente observações, métricas teacher/regressão, arrivals e trace_meta do recibo original s0; hashes de trace/reply diferem (não se afirma identidade bitwise de toda execução).

| Comparação | W máx/RMS | Aumento resíduo máx/RMS | Gradiente máx | Trajetória pré/pós (máx normalizado) |
|---|---|---|---|---|
| MP vs Python | 0 / 0 | 0 / 0 | 0 | 0 / 0 |
| MP vs Rust | 2,220e-16 / 4,277e-17 | 0 / 1,388e-17 | 1,388e-17 | 3,886e-16 / 9,021e-17 |
| Python vs Rust | 2,220e-16 / 4,277e-17 | 0 / 1,388e-17 | 1,388e-17 | 3,886e-16 / 9,021e-17 |
| Rust vs Python | 2,220e-16 / 4,277e-17 | 0 / 0 | 1,388e-17 | 3,886e-16 / 9,021e-17 |

Todos os checkpoints e regressões, tamanhos de propostas por etapa, path/permanence/violation e custo/chegada nos casos que chegaram passaram. Dois ciclos de Adam dentro de cada motor com delta replay zero, 1.513 admitidos e 24 minibatches por atualização. As 6 referências sem chegada por braço impedem o gate original MP04: não é piora medida de precisão MP nem certificação de qualidade de controle. MP trace 153.819.904 bytes bruto/43.909.901 comprimido dentro da guarda, não memória máxima do processo/GPU.

## 4. Adversários preservados e Checklist Apêndice E

Todos os sete testes antigos MP03 reais aprovados sem skip: positivo 6D, recurso, corrupção, perda, timeout, cancelamento+retry e recusa de rota pública. O positivo reproduziu exatamente 76 submissões/readbacks, 29.472 candidatos, 1.387 f64 poupadas, deltas max/RMS 0, upload948.920/download1.650.432/pico buffers96.064 B, mesmas contagens 853/3.232/24.000 de replay. Nenhuma ampliação de rota ou capacidades. MP03 negativo/recuperação conserva f64 exato conforme asserções antigas. O candidato não altera F1/F6 nem MP08. Recomenda-se integrar somente os dois blobs F7 e este parecer no main atual (já contém MP08); os dois instrumentos F9 e suas dependências permanecem atestados pelo commit isolado e workflow fixado; não incorporar ao gate público fora do seu conjunto completo de dependências. A composição completa exige MP09/MP10 independente.

| Item | Critério | Responsável | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato | F7/F9 | Worker MP privado, MP02 intacto, rota pública recusada | CONFORME |
| 2 | Status/diagnóstico/proveniência | F7/F9 | Zero rejeição, 422 trabalhos reais, fallback e limpeza preservados | CONFORME |
| 3 | Testes prévios | F7/F9 | Node 6/6, 34 offline, regressão old-fail/new-pass, sete casos MP03 reais | CONFORME |
| 4 | Confronto independente | F9 | n20-s0-u2 todos os braços e oráculo, mesmas escolhas/máscaras, três checkpoints, Adam, trajetórias, sem aceite MP04 por chegada | CONFORME |
| 5 | Ownership | F7/F9 | Dois arquivos F7, dois testemunhos F9 isolados, três documentos autorizados, EPI/MAX/stable intactos | CONFORME |
| 6 | CPython/Pyodide | F7/F9 | Referências reais Python/Rust, oráculo CPython e MP no Worker compilado, escopo 20D s0 funcional | CONFORME |
| 7 | Schema/migração | F7/F9 | Nenhuma mudança de DTO/persistência pública | CONFORME |
| 8 | Evidências | F9 | Identidade source/tree/manifesto/ZIP/CRC/roster/métricas, sem alegar tempo ou hardware | CONFORME |
| 9 | Experimental | F7/F9 | Apenas rota privada, nenhum Automático/hardware | CONFORME |
| 10 | Limitações | F9 | 2/8 chegadas, MP04 inconclusivo, 20D s9/s17 históricos incompletos; MP09 e MP10 etapas separadas | CONFORME |

## 5. Parecer independente

Parecer F9: accepted

Commit SHA auditado: bd9e08a5a5c7d7c77fa20bb7d5fcc3d9f5ab2ed3.
Revisor independente: F9, distinto da frente produtora F7.
Data (UTC): 2026-12-24.

**Decisão:** aceitar os dois arquivos F7 exclusivamente para o reparo funcional de compilação e execução nativa privada 20D s0/u2, incluindo paridade científica dentro das comparações descritas, com saldo positivo de avaliações e todos os adversários preservados. Não altera o resultado científico original MP04 nem permite promoção do Automático, produto público ou extrapolação de desempenho físico. O Maestro integra o código e atualiza o estado; próximos pacotes devem demonstrar composição independente.
