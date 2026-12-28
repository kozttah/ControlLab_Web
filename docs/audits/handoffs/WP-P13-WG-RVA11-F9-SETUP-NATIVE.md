# Parecer independente F9 — WP-P13-WG-RVA11-F9-SETUP-NATIVE

Gate prospectivo de abertura privada Q01 em Worker software real executado e aceito no escopo de engenharia; não demonstrou redução significativa do tempo global de abertura.

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato | Sim | Seed0 Q01 u40 cap96MiB, reserva71437752, apenas abrir e fechar com serial/width2 explícitos; default ausente serial. | CONFORME |
| 2 | Status e proveniência | Sim | 11 aberturas sucesso com generation0/clock0/committed0/ready e source/teacher sem treino; fonte/tree/manifest/bundle exact. | CONFORME |
| 3 | Testes | Sim | Literal 14/14 offline, preflight e build; cinco pares fresh alternados + seis arms negativos/default, aceitos pelo checker. | CONFORME |
| 4 | Revisão independente | Sim | Download de ZIP independente, SHA, receita parseada e validada, nested reverse, contadores e distribuição recomputados. | CONFORME |
| 5 | Ownership | Sim | Onze arquivos F9 apenas, sem mudar source F7 aceito ou R09; fonte assessed imutável. | CONFORME |
| 6 | Worker/build | Sim real software | Literal CI job passo5 completo/success, Chromium151.0.7922.34 Worker real, esbuild canônico, cinco pares. | CONFORME |
| 7 | Schema/lifecycle | Sim | 273 buffers created/destroyed,14 devices fechados, zero proxy/errors/compute/readbacks; recusas e rollback sem publicação. | CONFORME |
| 8 | Evidência | Sim | Artifact18013584040 ZIP9879B SHA16e401a2..., receipt102668B SHA b3504e5f..., source pin e manifest231. | CONFORME |
| 9 | Classificação | Sim | Peak outstanding promises 1→2, paired ratio0.9996047×; sem evidência de aceleração global na execução software. | CONFORME |
| 10 | Limitações | Sim | Sem first work/lazy-compilation, treino, ator, física, memória real do driver, PH04, Auto. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — integração e QA científica.
- Commit SHA auditado: 3e5608cc241c89ae222d7921329c749174cbd9cc
- Tree auditada: ebbd09baf8833608eb171782d0a0e25590580857
- Data (UTC): 2026-12-28
- Veredito F9: accepted
- Escopo: native software opening-only private Q01 compile-wave engineering, no performance qualification, hardware, numerical training, quality, first work, Auto, product, stable or EPI/MEPI.

**Identidade imutável e evidência:**
- Manifest SHA256 `217ba29d00c3c5fa84ab72e325600072133fb1c8de6a3326b342113b40fc1166`, 231 paths; workflow blob `6bde420cf3fa4244e1956388f81dc20f70a0e8c9`, estado blob `8053b35db2562466a37493f0c328363c1b355858`. RVA10 e RVA07 accepted; RVA11 pending no candidato. Onze novos arquivos remotos conferidos antes do run.
- Run `52205857145`, job `161438085798`; literal do WP (governance, pytest, typecheck, build, timeout1800 browser_gate e timeout60 check_receipt) passo5 concluído success e upload success; artifact `18013584040`, tentativa1, branch main, head exato `3e5608cc241c89ae222d7921329c749174cbd9cc`. ZIP 9879 B SHA256 `16e401a2a38e6b8a1866b835cdd12b78a2450122a8f7d8be6425c374af96262a`, contém apenas status.json112 B e receipt.json102668 B SHA256 `b3504e5f3e65865ee3c08cd3a268eaa0823f6bd2ab1576467569388dc9380599`. F9 baixou independentemente e verificou ZIP SHA/size, artifact identity, status success true hardware false qualified false, receipt source commit/tree/manifest e os dois bundles exatos.
- Bundle session SHA `44f670d156522215145fdf18fa86f55a45f04831508acb2a3b436d3d2d0fda47`, registry `ce741426a4df1cd9f2caad54eb58cedd95d0f9f6a6eef2245c18161bba72fb68`, compilados de fechamento regular esbuild0.25.5 e previamente conferidos no checkout íntegro. F9 rodou `validate(receipt)` e `verify(environment=False)` independentes sobre o candidato local pinado; nested setup/fusion/A2/A3/R2 reverse maps conferem exatamente. Sem raw arrays no artifact, receipt abaixo de cap256KiB.

**Execução real e cobertura** (não confundir outstanding JS promises com paralelismo interno do driver):
- Cinco pares fresh S/W,W/S,S/W,W/S,S/W, dez Workers/Pyodide/browser/device próprios; cada uma 18 marcas monotônicas, peak outstanding real de1 serial/2 width2 nas waves, 9 shader modules/9 compilationInfo e 10 async pipelines, mesmas9 WGSL source hashes, mesmos5 uploads/IDs (46340B por abertura) e bind layouts; serial e width2 preservam mesmo source identity após redigir owner/token, modelo, seed0, reserva71437752, checkpoint inicial generation0/committed0/clock0/ready. Cada abertura aloca e destrói 21 buffers 1570148 B sem duplicate destroy; zero createCommandEncoder, dispatch, submit, copy, map, readback, minibatch, sync pipeline, erro de native, proxy ativo. 10 timed: 100 pipeline calls, 90 info, 210 buffers created=destroyed, 50 uploads, 10 devices opened/closed; todas iguais ao roster.
- Default: serial peak1, sem setupProfile, 21 buffers, 9 infos+10 pipelines, mesma fonte/shader/uploads e cleanup. Guard cap1: resource_limit, adapter+device opened/destroyed, zero buffers/compile. Soft: software_refused, só adapter, zero device. Badmode: unsupported_profile antes do adapter, zero native. Info_error: injeta erro na resolução real primeira info, 2 infos em primeira wave, sem pipeline, compute_failed, 21 destroyed, nenhum partial session. Cancel: 3 infos, exactly2 pipeline promises, abort após segunda, cancelled, sem wave seguinte ou publicação; espera late settlement observada, 21 destroyed. Seis arms default+5 guardas fora de estatística.
- Total 16 arms: 15 adapter,14 device requests/14 closes, 273 buffers created=destroyed (aggregate allocation20411924 B, não memory peak), 104 modules/infos,112 async pipeline begins,78 binds,65 uploads602420 B. Todos cleanup true, zero native errors e zero liveProxy. Nenhum compute/readback/treinamento em qualquer braço. Não extrapolar para trabalho útil.

**Tempos medidos software, sem hardware ou claim de aceleração:**

| Estágio | Serial mediana ms (IQR ms) | Width2 mediana ms (IQR ms) | Diferença pareada S−W mediana ms (IQR ms) |
|---|---:|---:|---:|
| adapter_start | 2.400 (0.100) | 2.500 (0.100) | 0.000 (0.200) |
| boot | 2619.900 (73.400) | 2637.600 (41.200) | 17.100 (16.200) |
| buffers_start | 2.500 (0.000) | 2.400 (0.100) | 0.200 (0.200) |
| bytes_start | 3.000 (0.500) | 3.100 (0.000) | -0.100 (0.500) |
| descriptor_start | 6.600 (0.500) | 6.100 (0.300) | 0.400 (0.400) |
| device_start | 1.200 (0.000) | 1.200 (0.000) | 0.000 (0.100) |
| kernel_start | 52565.700 (778.500) | 52213.300 (1521.800) | -161.200 (468.600) |
| opening | 56894.900 (770.400) | 56493.500 (1591.200) | -22.900 (492.400) |
| source_start | 3075.100 (16.300) | 3056.800 (29.300) | 2.500 (42.900) |
| trainer_start | 1318.500 (38.400) | 1214.200 (17.000) | 127.500 (55.500) |

Razões pareadas S/W: 0.9996047356, 0.9888426383, 1.0060821156, 1.0106527732, 0.9973591127. Mediana 0.9996047356×, IQR 0.0087230029, width2 mais rápido em apenas2/5 pares. A mediana das razões de pares é o indicador principal, não a divisão de medianas isoladas. Boot separado, abertura global ~56–58s dominada por kernel compile ~52s; trainer mediana 1318.5→1214.2ms, diferença pareada 127.5ms, insuficiente para ganho global. Conclusão: concorrência das promessas verificada, mas sem redução consistente no ambiente software observado. Não inferir que driver possui execução em paralelo real ou que hardware físico se comporte igual; eventual trabalho preguiçoso após init não foi executado, tampouco medição de memória do compilador. Manter seleção serial original/default e opção width2 privada experimental sem promoção. Nenhuma extensão automática, retune ou repetição neste WP. Encerramento **accepted** referente exclusivamente a equivalência e instrumentação opening-only, não meta de performance.
