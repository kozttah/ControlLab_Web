# Handoff F9 — WP-P13-WG-MP15-F7-PHYSICAL-HARNESS

**Parecer:** ACCEPTED — exclusivamente engenharia do harness privado de diagnóstico físico, executado em Worker real Chromium com adaptador software. O pacote local está apto ao ensaio voluntário do coordenador em dispositivo; não comprova velocidade física, qualificação científica, MP05, MP16 ou promoção pública/Auto.

## 1. Identidade do candidato e planejamento prospectivo

Autorização do coordenador: «Medir desempenho físico experimental» em 25/12/2026, após MP13 diagnóstico aceito. Adendo normativo e novo plano main `55e3dffa274432ca55ad708303cd19f055a0e4e9`; 416 registros, 381 aceitos antes do MP15, sem mudar aceites anteriores, dependências/comandos/limiares MP04–06. State SHA-256 `cd83bfcac4b9a424a4dfe8e2481dfb2523f4787460a5b8b68f81ef6eef219df5`, arquitetura `be2450674c6ff5825a7cd460e635e1f0720e9183ea94e9bc9e2ba7b530db06ef`. A F9 verificou candidato imutável `c0e4fceebd302bb6b814f8f2a8054c95a6d43a7f`, árvore `e918fcfb095ffd0bef969af18bac7529adba2bdf`, exatamente 35 caminhos adicionados frente ao parent de planejamento: 25 harnesses históricos F9 isolados (idênticos MP13), nove arquivos F7 privativos e um gate novo F9. Não há mudança em produto, rotas, worker de produção ou EPI/MEPI/MAX/stable.

| Caminho em `tests/performance/webgpu_product/physical/` | Blob exato |
|---|---|
| LEIA-ME.md | `ef06265e1b55eced542151c85c641fbb44cc29da` |
| cache.py | `6284292285780000eb1f03094390b6d3c0372989` |
| contract.mjs | `d871289cae441dcdf42a365e7625ade507ac7789` |
| harness.mjs | `bbba2cc199d1577384e594a6532993e032853927` |
| index.html | `4978c153145d5bdc5955856f39942e19c4915050` |
| pack.py | `9eae75fd3297dec7292de93e4ba7d0375f25e5e5` |
| serve.py | `910a7bd383479496f44b9989b64ad31b950528f9` |
| test_harness.mjs | `35e4a12ef06a1798090f6a10f88ea46381edab8b` |
| worker.mjs | `5d2c197d88b3868ca9a25929274367f3febe5497` |

A F9 mantém teste independente fora do carve-out F7: `tests/performance/webgpu_product/test_mp_physical_harness_gate.py` blob `2735061f8c9c8bb26b2edfa70c34ebdf492e356f`, SHA-256 `a90dfeefaff92a48c2e6a4f4f72c1f6d0ad0ee9b61ba993ebfc7ef89923ad97b`. Workflow `.github/workflows/wg-mp15-physical-harness.yml` blob `4493f8f39772b4ac1ec9c12bee4081b11fc97e3f`/SHA-256 `e32ca36c7732cda30b1e5c1070557e18ed30dbd6d1176a28537daff741dae4f0`, arquivo efetivo no head do run `3e15c0690ee033032fbff74079d6acb02813c727` idêntico ao pin prospectivo. F9 verificou 45 pins na árvore recursiva, sem SHA divergente, três pins documentais, Bash/YAML e AST dos cinco heredocs. A build idêntica ainda contém o produto auditado MP13 `e0d154b7a9dff2dc9e17ace633e1ea94bac19ef5` / árvore `d137d5b758614c837e1506fefba625af3d9ecf3a`, release manifest `a6b409ecb50684db2d8b5b70ebe72001c9df58dfe2e372928c13a83a7018f884` e 48 assets exatos. Diferenciar identificação do produto auditado e do harness novo.

## 2. Gate literal independente

Run `51754756272`, job `159995704315`, attempt 1 em main: sucesso de todos os steps, incluindo instalação pinada Node24.22.1/Python3.12.14/Rust1.100.1, format/lint, governança, build, verify-release, Chromium real 151.0.7922.34, literal completo e package pós-pass. F9 executou localmente Ruff0.11.13 format/check e coleção literal (10 testes); local Chromium indisponível, não se atribui execução local de browser. A execução real é a do CI imutável.

Receipt `17836930405` ZIP1.360 B SHA-256 `dad052696987045d3cc655bbcdc4ebe1aba2d2941f87d5525a093a0946c25c98`, CRC4/4, identity/source/tree/manifest/browser exatos; JUnit projetado de 10 nós esperados, 10 distintos PASS, returncode0, zero desconhecidos/duplicates/skips/failures/errors. Status stage=engineering_complete, success=true, software_only=true, MP15/MP05/physical false no recibo antes deste parecer. Cinco testes Node do produtor invocados dentro do gate F9; todos passam. O gate não aceita substituição da GPU física por software; Chromium software testemunha somente engenharia.

Testes auditados: identidade integral 48 assets e três fixtures, pacote 10 assets + manifest, launcher efetivo servido só no loopback 127.0.0.1 com MIME JavaScript/WASM correto; classificação/privacidade por categoria; recusa normal de software na UI e JSON download; dois quartetos completos com opt-in diagnóstico software em Worker real (desktop curto 6D e mobile curto 6D), Python/Rust/MP off/on, refs CPU e Rust de execução efetiva; recusa de manifest corrompido, GPU indisponível, cancel e injeção de requestDevice rejeitado em Worker; suite Node F7. Erro, fallback ou amostra incompleta não vira êxito. Em todos os quartetos os dois MP preservam projeção determinística do mesmo engine, atualização efetiva 2 e referências declaradas; native submissions/readbacks 76/76, 29.472 linhas e bytes 948.920 upload/1.650.432 download, witness de dispatch/read/submit concordante, nenhuma falsa substituição por fallback, MP cap desktop 0/40.349.864 B transporte64 MiB, mobile grant0 ambos transporte54.588.288 B, cleanup ativo zero. Estes são critérios do gate literal aprovado, não timings publicados nem qualificação científica entre engines. O harness stock observa reserva/limpeza, não prova hits/skipped rows em hardware; não atribuir ganho especificamente ao cache sem evidência independente do dispositivo.

## 3. Pacote entregue, integridade e operação

Artifact `17835204445`, ZIP de 26.007.395 B, SHA-256 `266ddd2beff1a021d2f065f17a62b6ec58713bca6ef5e33d9b643a1039fdae71`, CRC60/60. F9 verificou independentemente todos os 60 paths (10 assets harness + 48 release + 2 manifests), tamanho e SHA-256 de cada 58 entradas, ausência de duplicata/symlink/arquivo extra/path absoluto/traversal, sete arquivos fonte incluídos correspondem exatamente aos blobs F7 acima. Bundle manifest SHA `fef3ad3968049cb7e184276b3e456b24b42ef6ffe7898e6bf842bbc4eb25cb29`; release manifest SHA exato acima; receipt package-identity source/tree e 60 arquivos confirmado. Três fixtures raw SHA: n6-s0-u2 `62acbdd3d5c3475690ac054d8ab2fad7400a156fa39d17630c5ed84639d48c92`, n6-s0-u40 `ac75e06877d2ec196c27dabb4e941caa21679f344eb05be5b633e5c62a5ca15b`, mobile n6-s0-u2 único override de profile `7abc228e139481bdffa0e5e908a45a3e789152ea9263c22440e28d64020a8d03`. O pack foi gerado somente após sucesso literal; o teste também reconstrói e verifica o pacote idêntico.

Operação permitida: extrair ZIP, iniciar `python3 serve.py` no Mac/Linux (ou `py -3 serve.py` Windows), abrir `http://127.0.0.1:8765/` no navegador local atualizado, executar ensaio curto em primeiro plano, salvar JSON voluntário; 40 updates opcional somente desktop após viabilidade. Smartphone exige HTTPS aprovado com bundle exato; não usar HTTP LAN ou preview anterior. Nenhuma publicação Pages, nenhum upload automático. JSON bounded, sem trace/pesos/arrays privados, sem UA bruto/série, somente categorias de adaptador/navegador/OS e hashes/métricas. Um quarteto é smoke, não benchmark robusto; a medição host é ready→train RPC→terminal, inclui cleanup/projeção e transferência do resumo, separa init/Worker novo; não é browser/process cold. Software, identificação desconhecida, fallback, cancelamento e hidden/incompleto não são medição física qualificada. Não afirma cross-engine ciência, MP04 original continua inconclusivo, MP05/MP06/MP16 pendentes; não expõe seletor público, não altera Automático, EPI, MAX, stable. F9 manterá escopo diagnóstico ao auditar receipt enviado pelo coordenador.

Não juntar os 35 caminhos isolados à main/CI normal: nove F7 são harness/test-only, pack.py depende dos helpers F9 congelados que intencionalmente não estão no CI público, e não é ponto de entrada de produto. Preservar candidato/workflow pinado e artefato auditado, integrar somente estado, handoff e conclusão documental aditiva. Não duplicar os helpers científicos nem alterar o gate E Firefox ou publicação geral. Não reclassificar negativos históricos.

## 4. Checklist Apêndice E

| Item | Critério | Responsável | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato | F7/F9 | Worker privado, nenhuma rota/contrato público novo | CONFORME |
| 2 | Status/diagnóstico/proveniência | F7/F9 | Estados tipados, witness native/refs, identidade produto+harness | CONFORME |
| 3 | Testes prévios | F7/F9 | Node5/5, Ruff, gate CI literal10/10, sem skips | CONFORME |
| 4 | Confronto independente | F9 | Dois quartetos software reais, projeções MP exatas, referências efetivas; não ciência MP04 | CONFORME |
| 5 | Ownership | F7/F9 | Carve-out nove arquivos, gate F9 separado, 25 históricos idênticos e isolados | CONFORME |
| 6 | CPython/Pyodide | F7/F9 | Build real e Worker software Chromium pinado; nenhuma física | CONFORME |
| 7 | Schema/migração | F7/F9 | Somente JSON diagnóstico privado, sem DTO/seleção pública | CONFORME |
| 8 | Evidências | F9 | Dois ZIPs SHA/CRC, 60 arquivos, 58 assets size/SHA verificadas | CONFORME |
| 9 | Experimental | F7/F9 | Hardware software recusado no uso normal; smoke não timing qualificado | CONFORME |
| 10 | Limitações | F9 | MP04 inconclusivo, MP05/MP06/MP16 pendentes, sem Auto/UI; launcher loopback | CONFORME |

## 5. Parecer independente

Parecer F9: accepted.

Commit SHA auditado: c0e4fceebd302bb6b814f8f2a8054c95a6d43a7f.
Revisor independente: F9, distinto da frente produtora F7.
Data (UTC): 2026-12-25.

Aceite exclusivamente de engenharia do harness privado MP15, pacote local íntegro e teste funcional em software. Autoriza entrega do ZIP ao coordenador para diagnóstico voluntário; não autoriza automaticamente MP16, MP05, exposição pública ou decisão Auto.
