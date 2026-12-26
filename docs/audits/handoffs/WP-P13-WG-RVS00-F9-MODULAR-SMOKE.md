# Parecer independente F9 — WP-P13-WG-RVS00-F9-MODULAR-SMOKE

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato revisados | Contrato experimental isolado | F6 especificou a álgebra, F7 implementou e revisou a integração experimental, F9 congelou critérios e verificou a arquitetura em seis passes. Nenhum contrato F1 de RPC, consumidor F8 ou UI de produção foi alterado. | CONFORME |
| 2 | Status, diagnóstico e proveniência | Sim | Recibo sanitizado completo, SHA/tree/manifesto exatos, recusa normal e opt-in software, oito adversários de ciclo de vida positivos, zero erros page/console/uncaptured. | CONFORME |
| 3 | Testes analíticos anteriores à otimização | Sim | Quatro fixtures congelados originais e limites RVI00 V3 preservados prospectivamente; F6 preparou adversários de ordem, empate e VJP inválido antes do primeiro despacho. | CONFORME |
| 4 | Confronto independente | Sim | F9 revisou o gate e a testemunha nativa, comparou quatro fixtures com o oráculo congelado, validou os dois recibos independentes e verificou a literal na árvore reconciliada. | CONFORME |
| 5 | Ownership e valores esperados | Sim | Fonte e workflow experimental isolados, 12 hashes preservados, nenhum fixture/oráculo alterado na reconciliação; única diferença desde 395ea53c é a formatação EPI pelos respectivos responsáveis externos, AST e Ruff byte-exato verificados. | CONFORME |
| 6 | CPython e Pyodide no domínio anunciado | N/A — diagnóstico WebGPU browser isolado, não RPC/Worker | Oráculo CPython independente, testes estáticos/CPU e gate Chromium 151 software executados; execução Pyodide de produção explicitamente não reivindicada. | N/A |
| 7 | Migração e versão de schema | N/A — nenhum schema de produto | Recibo de diagnóstico experimental sanitizado e revisionado por F9, sem contrato persistido ou schema Worker de produção alterado. | N/A |
| 8 | Evidências e resultados anexados | Sim — sem benchmark de tempo | Runs 51966404686 e 51992077473, artefatos 17919341688 e 17928822457, hashes, matriz de quatro fixtures e contadores nativos registrados abaixo; sem resultado físico ou alegação de desempenho. | CONFORME |
| 9 | Classificação experimental | Sim | Recibo scope synthetic_isolated_modular_functional_software_only; fonte em tests/performance/webgpu_resident_modular, fora do Worker e da UI; nenhuma promoção para Auto ou release. | CONFORME |
| 10 | Limitações e falhas registradas | Sim | Recusas tipadas, oito negativos verificados, histórico do piloto monolítico preservado; nenhum resultado ausente/partial aceito; limitações de cobertura e dívida CI mypy em rust_bridge documentadas abaixo e encaminhadas ao responsável, fora deste WP. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — integração e QA científica, não implementadora.
- Commit SHA auditado: db6f2b2ee0682624bb13fc874f2fe0e0fa347c4d
- Tree auditada: 23a9d3098d4750b30e7066904087b3558324c3a8
- Data (UTC): 2026-12-26
- Veredito F9: accepted
- Escopo: somente gate funcional experimental sintético, isolado, adaptador WebGPU software. O CI global mypy não está verde; não é parte do comando literal RVS00 e não se declara aceite de produto, GPU física, desempenho, Worker de produção ou Automático.

## Parecer final após reconciliação da main

**ACCEPTED_BY_F9 — exclusivamente gate funcional experimental isolado em WebGPU de software.** A F9 verificou toda a literal de aceite, em duas partes no mesmo commit/árvore imutáveis, sem alteração das fontes experimentais, sem reduzir o trabalho e sem dispensar o formatador global. A decisão histórica de diagnóstico isolado é mantida abaixo; não há aceite retrospectivo de RVI00 ou MP18, nem liberação automática de RVI01–06.

### Reconciliação independente
- Candidato main `db6f2b2ee0682624bb13fc874f2fe0e0fa347c4d`, tree `23a9d3098d4750b30e7066904087b3558324c3a8`. Única diferença em relação à main anterior 395ea53c99e575b623ea41724fa5d54fc84b7d06: correção externa de formatação de `tests/performance/epi_webgpu/verify_epi24_python_oracle.py`, blob antigo b346df66808391f6d2e460b245b6d95ec36f5e54, novo 00ab727147cbbb833a942eb505313ddad9fd09d4. F9 confirmou AST idêntica sem atributos de posição e saída Ruff 0.11.13 byte a byte igual ao novo blob (line-length=100, target py312); novo blob é ponto fixo da formatação. Nenhum arquivo EPI foi editado pela F9 ou pela frente modular.
- Clone público exato e limpo: `python scripts/project_governance.py` exit 0 (385 aceitos, 429 pacotes, 33 corretivos); `python scripts/check_python_format.py` exit 0 (Ruff 0.11.13, 1.982 blocos legados em 141 arquivos, 410 arquivos estritos). No diretório experimental, `sha256sum -c SOURCE_SHA256.txt` 12/12; `node static-test.mjs`, `python cpu-order-test.py` (4/4 fixtures exatos), `python cpu-adversary-test.py` (adjacência, empate estrito, ausência de válido, VJP selecionado inválido) passaram. Manifesto 33327b6cdf978bd856ac0e8f6fc7c4f0f5d0dbcab11989db8da394950042c19f, gate 800cb425f04bd4f73853965dcbca80529fae3fb9dd9ec2340bcb9d24e53daa85 e workflow 92b21638c5cb225f9cc293f387730af0abd5bb89a09443fe21e054441bb4e95e preservados.
- Complemento remoto da mesma literal: execução GitHub Actions **51992077473**, job **160752417391**, status success, todos os passos retornados success; checkout SHA/tree verificados nos metadados/logs. Workflow repetiu as verificações de manifesto, estático/CPU e executou browser_gate.py com timeout 300 s e pins intactos. Artefato 17928822457, ZIP 1.834 B digest SHA256 9568573707acd55bf6d977380ba42944de51936b16f4e497eab9f81af6667bbb; maestro materializou e verificou CRC e único membro receipt.json, 7.310 B. F9 recebeu o recibo sanitizado integral, recalculou SHA256 8528c6b6e9edad59aa1366924700941cabfd3c9167914f958bb514f121799ea9 e conferiu seu conteúdo independentemente. Identidades source_sha, source_tree e manifest exatas; stage complete, success=true, Chromium 151.0.7922.34, software=true, normal_refusal=true.

### Resultado reproduzido
Os quatro relatórios repetem os valores científicos da primeira prova (tabela histórica abaixo): erro máximo score 2,38419e-7, endpoint 6,31809e-6, gradiente 2,71946e-7, p95 relativo 3,36936e-6; regret local máx./p95 zero. Ações, scores e gradientes da redução estrita do próprio shader coincidem exatamente nos dois perfis, erros zero. Ring 81 origens válidas/81, 405 candidatos iniciais/405 válidos, descida 162/162 válidos em 54 origens, 81+81 VJPs, empates 17/17; VANT 69 origens válidas/131, 655 candidatos iniciais/257 válidos, descida 150/114 válidos em 48 origens, 69+69 VJPs, empates 11/12. Exclusões de gradiente 139,82,26,18 respectivamente; masks/terminal/commands permanecem sob os predicados exatos preregistrados. Todos os critérios científicos e de engenharia permanecem satisfeitos.

Contadores finais reproduzidos: 20 dispatches reais, 10 encoders/submits/copies/maps/getMappedRange/unmaps, 14 writes, 10 buffers criados/destruídos, 10 pipelines assíncronos (zero síncronos/indiretos), 6 módulos/consultas de compilação, 2 bind groups/layouts, 116 eventos de testemunha, ordem exata, nenhuma leitura intermediária. Cada busca gulosa possui seis dispatches com um submit/copy/map terminal. Ring/VANT alocações 1.787.640/1.787.604 B, uploads/downloads 41.812/117.936 e 58.172/169.232 B respectivamente. Todos os oito negativos verdadeiros, sem erros page/console/uncaptured, zero diagnóstico de compilação positivo. Inicializações 15.710 e 16.739 ms abaixo de 75.000 ms; variação frente à primeira prova não constitui evidência de aceleração.

### Limites da decisão e CI geral
O CI A–G de push **51991145685**, no mesmo SHA, tem etapa de formatação aprovada, mas o job A - Python static 160749433518 falhou separadamente no mypy de scripts: três atribuições de None incompatíveis em `control_lab/optimization/optimal_control/rust_bridge.py`:1341 e :1368. Esse arquivo não pertence ao WP RVS00, e o mypy não integra sua literal. Não declarar CI global verde nem alterar rust_bridge nesta frente sem pacote próprio; encaminhar a dívida ao responsável. O aceite RVS00 é restrito ao gate literal registrado, não ao produto inteiro. Nenhum resultado físico, desempenho Worker, ganho de tempo, política de controle, treinamento completo, release ou Auto qualificado.

A F9 recomenda que eventual continuação modular de treinamento residente seja prospectiva, com decisão do coordenador e novos critérios, preservando o histórico bloqueado e a separação de ownership. Stable, EPI/MEPI, Auto e produção intocados pela presente auditoria.

---

## Histórico preservado — primeira execução isolada (diagnóstico, não aceite à época)

## Decisão
**PASS funcional experimental no adaptador WebGPU de software, sem aceite formal do WP.** A composição modular residente executou efetivamente os dois perfis sintéticos congelados, com os quatro fixtures completos, na primeira tentativa. Não é medição de ganho, teste em GPU física, validação do Worker de produção, qualificação de política de controle, promoção do Automático nem autorização para publicar a implementação. O pacote permanece PENDING: o comando literal de aceite não passa pelo formatador global, por dívida externa à frente.

## Identidade e origem da prova
- GitHub Actions, execução 51966404686, job 160671050723: todos os 13 passos concluídos com sucesso; checkout imutável main commit 4f6ec4ccae5c8dd5b004dcafe745aa863ab549d2, tree 838043831bf29c049b5b3d53399f30dc7f464ac5. Verificados diretamente os metadados e logs do job e a identidade atual da main.
- Artefato 17919341688, ZIP 1.845 bytes, SHA256 db4af0bb5576c93510b0b3684928556611d829d08b541142b865a786bde7dd90. Teste CRC íntegro, membro único receipt.json (7.326 bytes), SHA256 1ec170e49a079003f275141f6ac4eb201472488041eda83207b56f33aac57d4d. JSON completo, success=true, software=true, normal_refusal=true, identidade de commit/tree exata.
- Manifesto fonte 33327b6cdf978bd856ac0e8f6fc7c4f0f5d0dbcab11989db8da394950042c19f (12 entradas verificadas); browser_gate.py 800cb425f04bd4f73853965dcbca80529fae3fb9dd9ec2340bcb9d24e53daa85. Chromium 151.0.7922.34. Os testes estático (host mock), CPU de ordenação e adversários CPU foram executados antes do browser; os quatro fixtures/oráculos não foram alterados. Preservados os três insucessos históricos de RVI00 e seus limites; nova arquitetura e novos contadores foram congelados antes do despacho real.

## Evidência numérica independente
Valores máximos por fixture na comparação all_vjp com a referência congelada (p95 relativo na quinta coluna):
| Fixture | score | endpoint | gradiente | rel95 | regret máx./p95 |
|---|---:|---:|---:|---:|---:|
| ring inicial | 1,21027e-7 | 4,47504e-7 | 1,36661e-7 | 1,57537e-6 | 0 / 0 |
| ring descida | 1,19209e-7 | 4,38078e-7 | 1,34110e-7 | 1,44041e-6 | 0 / 0 |
| VANT inicial | 2,38419e-7 | 6,31809e-6 | 2,71946e-7 | 3,02632e-6 | 0 / 0 |
| VANT descida | 2,38419e-7 | 6,29900e-6 | 2,38818e-7 | 3,36936e-6 | 0 / 0 |

Todos abaixo dos limites congelados (1e-4, e regret95 1e-5); regret local à etapa, sem incumbente. A busca residente reproduziu exatamente ação, score e gradiente da busca estrita independente no mesmo shader FP32 (erro zero em ambas as fixtures iniciais). Ring: 81 origens, 405 candidatos iniciais válidos, 162 candidatos de descida, 81 VJPs iniciais e 81 finais, 17 empates iniciais e 17 finais verificados. VANT: 131 origens, 655 candidatos iniciais (257 válidos), 69 origens com candidato válido, 150 candidatos de descida (114 válidos em 48 origens), 69 VJPs iniciais e 69 finais, 11 empates iniciais e 12 finais. Os contadores científicos coincidem com a reconstrução independente por all_vjp, incluindo ausência de candidato. Os adversários CPU demonstram a regra de comparação estrita, empates, ausência de proposta e seleção de score válido com gradiente não finito sem fallback ao segundo candidato. O último é testemunho CPU, não novo ensaio WGSL.

## Prova física de chamadas da API nativa no browser de software (não GPU física)
A testemunha interceptou métodos WebGPU reais e validou 116 eventos, ordem exata e ausência de leitura intermediária. Cada greedy executou seis passes (score inicial y=5, redução inicial, VJP inicial, score descida y=3, redução final, VJP final) em um encoder, um submit, uma cópia e um map/getMappedRange/unmap. Em cada perfil houve cinco pipelines assíncronos, três módulos e cinco buffers residentes, com reuso na descida. Os dois perfis somaram 20 dispatches, 10 submits/cópias/maps/getMappedRange/unmaps, 14 writeBuffer, 10 createBuffer/10 destroy, 10 pipelines assíncronos e zero síncronos/indiretos, 6 módulos e 6 consultas de compilação, 2 bind groups/layouts, exatamente conforme a arquitetura registrada. Alocação ring 1.787.640 B, VANT 1.787.604 B (limite experimental 32 MiB; não é memória total do browser); uploads/downloads ring 41.812/117.936 B, VANT 58.172/169.232 B; estes incluem chamadas de oráculo/controle. Não inferir redução percentual de tempo a partir de contadores.
- Compilação: zero erros, avisos e mensagens informativas em ambos. Inicialização 23.182 ms ring e 26.386 ms VANT sob limite diagnóstico de 75.000 ms, sem perda de dispositivo na execução positiva. Esses tempos incluem compilação em software e não são benchmark de desempenho; não comparar com tempo interrompido da V3.
- Todos os oito negativos reais aprovados (limite de memória, cancelamento pré-init, reinicialização, entrada não finita, cancelamento de execução, perda de dispositivo deliberada, fechamento e tentativa de executar fechado); zero erros page/console/uncaptured nos positivos e negativos.

## Bloqueio formal e encaminhamento
O comando literal registrado inclui python scripts/project_governance.py e python scripts/check_python_format.py antes do diagnóstico. Com Ruff 0.11.13, o formatador retorna exit 1, exclusivamente:
`tests/performance/epi_webgpu/verify_epi24_python_oracle.py: 8 unbaselined formatting block(s)`.
Para eliminar dúvida de versão, o EPI blob remoto da main 4f6ec4cc é b346df66808391f6d2e460b245b6d95ec36f5e54, idêntico ao local testado; script de formatação a603c6410aad701fc605021345bf95f620aef9c3, baseline 9c1978548b02c71cf7ba46958331f378aa6904ad e pyproject da41a1b299c08d5c9027a85aa803d7980cbcd5b3 também idênticos. Nenhum erro de formatação RVS. Não editar EPI, não alterar baseline para absorver dívida nova, não desabilitar o gate. Encaminhar aos responsáveis Work/Neon: correção somente de formatação Ruff no próprio arquivo, com revisão do diff e push main, sem efeito semântico; comunicar SHA. F9 deve verificar a mesma literal completa em main com correção externa e fonte experimental intacta antes de aceitar RVS00. Nenhuma repetição do diagnóstico isolado é necessária agora. Próximo passo após o aceite formal: prospectar pacote distinto de medida física experimental alinhada e comparação em dispositivo real, sem antecipar cobertura de Worker ou Auto.

F9 independente da implementação; nenhum arquivo de produção, EPI, stable ou configuração Automático modificado na auditoria.