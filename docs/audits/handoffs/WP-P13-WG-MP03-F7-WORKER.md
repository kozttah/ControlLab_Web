# Handoff F9 — WP-P13-WG-MP03-F7-WORKER

**Parecer:** accepted, exclusivamente integração funcional privada da VI harmônica critic-only em precisão mista MP03 no Worker compilado, com adaptador de software Chromium. F7 produtora; F9 independente (testemunho/observabilidade e auditoria). ADR-WG-P13-MP, docs/architecture/FASE_13_WEBGPU_INTEGRACAO.md, CL-DIR-001 Apêndice E. Dependências MP02-F1-SESSION e I04-F7-ASYNC aceitas anteriormente. Não constitui gate científico MP04, ganho temporal, hardware físico, exposição produtiva, seleção Automático ou fechamento da Fase 13.

## 1. Identidade exata e gates

Pai `58817ed25aed128829acfb0739d00a8f11088fb3`; candidato `7e30bfb998e2cd041166cef227cf7cdd170fd100`; árvore `5a68b226a5e0ecfa1be6734b859fe479b8dfc38d`. F9 confirmou via API GitHub commit/árvore não truncada e comparação remota de um commit, com exatamente estes cinco arquivos, sem outros arquivos alterados:

| Arquivo | Blob Git |
|---|---|
| web/worker/optimal_webgpu_mp_kernel.ts | 611534c39c8ae219dc70f3b8e7b2e2abdf65eb96 |
| web/worker/optimal_webgpu_mp_session.ts | 60b443a46700c248b33bd93a1d908bb2e72550f9 |
| web/worker/pyodide_worker.ts | 39bd0d2a2d454480f9ff23a6dd92d4f65578b65b |
| tests/unit/f7/webgpu_mp_worker.test.ts | 1de1dda8cb5674931dc1e4467071ad3d05a86527 |
| tests/wasm/test_webgpu_mp_worker.py (F9) | e2d0716849f4083652397073706330b4760bc349 |

SHA256 dos arquivos finais do kernel F7 `8fe2b2f81b0f2f934d0650d44c442b7c0aa4129660782ed393ef59d3beaf67bc`, Node F7 `59504cf39ca750ca65a61ef397d46a4e349c51b397b51673e8deb838452b7c0a`, testemunho F9 `24cf00231a9700f2862949534af8c397b96c72879d7b2a808ab50ac101d1312f`. Workflow pinado V5 blob `143a391165eace4e3ed0784692c560b444a76642`, SHA256 `c2f0cc0685e4c7fde3a2797b87feafedfc2e368b260379a73c5ad80ad5b68073`; diferença V4→V5 limitada aos quatro pins commit/árvore/kernel/Node. Cinco blobs conferidos independentemente por F9 antes do disparo.

[Run 51592654345, job 159461582612](https://github.com/kozttah/ControlLab_Web/actions/runs/51592654345/job/159461582612): workflow main `622b123207e5d97750837dfd3dfc7d3d1ad2597d`, tentativa 1 workflow_dispatch; F9 verificou o blob remoto do workflow no head do run, idêntico ao pin V5. Todos os passos success, incluindo verificação da fonte exata, instalação pinada, gate de formatação e lint, e execução literal do `acceptance_cmd` registrado para este WP no PROJECT_STATE.json: `python scripts/project_governance.py && npm --prefix web run typecheck && node --test tests/unit/f7/webgpu_mp_worker.test.ts && npm --prefix web run build`. Roster Node TAP **5/5** pass, zero fail/skip/todo; `python scripts/build_release.py --verify`; 7/7 testes reais Chromium, zero skips/failures/errors/ausentes; manifesto de 48 ativos únicos verificados por tamanho e SHA256. Manifesto SHA256 `7cf749132fe74fb14a5df9ca9984e76eee4052afc000901b5e9d88e376f9406d`, Chromium 151.0.7922.34. O script do gate valida todos os ativos no host e no fixture do navegador. F9 atesta a execução/verificação do gate, não uma leitura independente dos 48 ativos pós-publicação.

Artifact [17770692537](https://github.com/kozttah/ControlLab_Web/actions/runs/51592654345/artifacts/17770692537), `wg-mp03-sanitized-1`, ZIP 1787 bytes, SHA256 `72e50b9d0932d32dad4235ec4c3f081a74cd62b05dd9ce2981e65881e1917d17` coincidente com digest remoto; F9 baixou independentemente e verificou CRC de todos os três arquivos permitidos (apenas `browser-summary.json`, `receipt.json`, `status.json`). Recibo SHA256 `8cc98c285523a979ccdf0320ce78fc80a62cc79ddfd1f64a1d1f53346e9fcb20`; resumo `c118cd049b89f6d7c07d391742b13ebbffcfad1c862ecf26152efd3ccd76674e`. Status complete/success=true; roster_valid=true, sete resultados pass/class null, commit/árvore/manifesto/flags registrados. Não publicar logs brutos de runner; somente estes indicadores sanitizados.

## 2. Evidência de execução funcional e fronteira

O testemunho F9 carrega o bundle real do Worker e a wheel Pyodide compilada, em Dedicated Worker com flags explícitas de adaptação por software, não GPU física. Invoca o método privado `runPrivateWebGpuMp` após inicialização real, com o mesmo contrato MP02; a rota pública `private_webgpu_mp` e a publicidade de capacidades MP são recusadas. Não há novo DTO RPC público nem alteração da seleção de motor ou de persistência. Os observadores corroboram dispatch/submit/map/getMappedRange e descarte usando métodos nativos do navegador, sem substituir algoritmo ou resultados. Fronteira JS↔Python usa sessão com owner/token, geração/snapshot/digest, cópia/normalização de dados e release de PyProxy antes de await, `finally` para fechamento/limpeza; buffers limitados, não memória global do treino. Somente observações FP32 são produzidas pelo shader de RK4, critic denso e composição harmônica; classificação/guardas, reavaliação f64 e atualização do crítico continuam sob referência MP01/MP02. Nenhum valor aproximado de GPU é alvo de regressão final.

Fixture congelada VANT 6×2, caixa, custo unitário, 14×14, critic-only VI harmônica, GN OFF, 1536 pontos/96 validação, duas atualizações, seed0, warmup0, DTO SHA256 `f0873d1635cb97447292dba3edfdc2ad0d4558849441907e2730fd465c09d4e1`; negativos curtos 768/16, uma atualização. Não são 40 atualizações, treinamento conjunto, outras famílias, ator, LQR terminal ou 12/20D representativos. Positivo:

| Métrica | Valor |
|---|---:|
| Submissões/dispatch/map/read nativos e readbacks aceitos | 76 cada |
| Linhas propostas/observações admitidas | 29.472 |
| Reavaliações exatas vencedoras | 853 |
| Reavaliações exatas por linha | 3.232 |
| Reavaliações exatas de grupos | 24.000 |
| Saldo líquido de avaliações candidatas f64 evitadas | 1.387 (4,71%) |
| Upload / download | 948.920 / 1.650.432 B |
| Pico contabilizado buffers GPU | 96.064 B |
| Delta máximo / RMS função valor nos pontos do teste | 0,0 / 0,0 |

Saldo = 29.472−853−3.232−24.000 = 1.387 > 0; resultado de validação exatamente igual à referência de ausência de adaptador e deltas ∞/RMS ≤ 0,005/0,001 definidos no testemunho; não prova igualdade bitwise de todos os pesos, qualidade fora da amostra, política de controle, trajetória ou aceleração. Todos os 76 tickets monotônicos, hashes de 64 caracteres, contadores de ledger × proveniência × browser verificados; 1 pipeline compilado, zero rejeições, zero erros de scope, 4 buffers criados/4 destruídos, 1 device destruído, zero PyProxy ativo ao atravessar operação nativa; zero requisição ativa ao finalizar. A execução real API de software é corroborada pelo F9, mas a proveniência Python continua `hardware_execution_verified=false` (observações de chamador privado não constituem atestado de hardware). Não há evidência física, RSS/PSS, pico agregado, speedup medido ou promoção pelo critério 1,5×.

## 3. Adversários e correções antes do aceite

Os sete casos do roster final são positivo, quatro fallback tipados, cancelamento+retry e recusa de rota pública; referência integral sem adaptador também foi verificada dentro do positivo, e como fixture curta para comparação integral nos negativos. Resumo sanitizado e asserções confirmam:
- ausência de adaptador: 76 grupos com adapter_unavailable, nenhuma submissão/readback, referência Python f64;
- recurso: 26 grupos resource_limit, zero submissões e readbacks, descarte device; referência curta idêntica;
- corrupção do marcador: uma injeção, uma submissão/map/read, zero observações aceitas, invalid_readback no primeiro ticket e 25 device_lost após fechamento; referência curta idêntica;
- perda de device: uma injeção, uma submissão, nenhum readback aceito, 26 device_lost; referência curta idêntica;
- timeout: uma injeção, uma submissão, nenhum readback aceito, primeiro timeout e 25 device_lost após fechamento; referência curta idêntica;
- cancelamento: uma injeção durante map e uma submissão, código CANCELLED, nenhum resultado publicado, zero proxies ativos, descarte e retry no mesmo runtime sem GPU produz referência curta idêntica;
- recusa pública: nenhuma submissão; sem publicação de capacidade MP. Todos os perfis negativos produziram fallback integral f64 quando aplicável, saldo líquido zero e sem observações admitidas. Igualdade de critic/vi_history/validation exigida para fallback e retry. Guardas de limpeza e bloqueios de observações malformadas não foram removidas.

Histórico obrigatório de tentativas:
- V1 run 51576742771/job 159408514644 falhou no navegador, 7 casos sem aceite; somente classes Playwright/setup disponíveis. F9 removeu bootstrap frágil com alteração de importScripts fora do try e registrou listener privado isolado antes da importação do módulo real. Não atribuir causa exata V1 sem evidência.
- V2 run 51585387293/job 159437396891 falhou no gate format, antes do navegador; versão formatada fora da configuração do repositório. V3 corrigiu exclusivamente quatro blocos de formatação Ruff 0.11.13, AST integral idêntica, mesma carga/sete provas.
- V3 run 51588303052/job 159447098398: 2/7 (resource e recusa pública), cinco falhas de asserção sem localização no recibo. V4 preservou todas as 60 asserções, cargas, limites e lógica; acrescentou observabilidade sanitizada da linha da asserção, contadores de compilação/pipeline/scopes e motivos tipados, sem logs brutos.
- V4 artifact 17771066213: positivo 76 módulos/pipelines rejeitados, zero dispatch e erro de compilação no shader linha 7 coluna 42; cada caso curto GPU 26 rejeições, mesmo ponto. O local exato é `bitcast<f32>(0x7f800000u)` (= +Inf binary32) em bad_state; WGSL Finite Math Assumption proíbe const-expressões Inf/NaN antes da execução ([W3C WGSL](https://www.w3.org/TR/WGSL/#floating-point-evaluation)). A mesma construção existia em três retornos da rede. O resultado negativo foi preservado.
- V5 F7 substitui sentinelas Inf por estruturas locais FlowResult/TailResult com flags, interrompe avaliação antes de qualquer avanço com derivada inválida; f=false/ok=false e margens neutras obrigam reavaliação exata da linha no host MP01. No alvo, valor terminal 0 sem rede (equivalente à semântica anterior); demais equações RK4/MLP/composição e limites inalterados. F9 verificou diff e executou nova regressão Node em cópia isolada: kernel antigo + teste novo 4/5, primeira falha especificamente pela constante proibida; kernel corrigido + mesmo teste 5/5. Sete provas do navegador idênticas à V4; nenhum critério enfraquecido, nenhuma reexecução cega.

## 4. Checklist Apêndice E

| Item | Critério | Responsável | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato | F7/F9 | MP02 privado, sessão real Worker; recusa rota pública e capacidades MP; sem consumidor F8 neste WP | CONFORME |
| 2 | Status/diagnóstico/proveniência | F7/F9 | Ledger, contadores observados, falhas tipadas, ausência de atestado de hardware explícita | CONFORME |
| 3 | Testes prévios | F7/F9 | Guardas analíticas MP01/MP02 anteriores; Node 5/5 e sete testemunhos, regressão WGSL old-fail/new-pass | CONFORME |
| 4 | Confronto independente | F9 | Adaptador ausente f64, comparação da validação, delta máximo/RMS amostrais 0,0; negativos idênticos à referência, no escopo funcional | CONFORME |
| 5 | Ownership | F7/F9 | Cinco arquivos exatos: quatro F7, testemunho F9; nenhuma modificação de tolerância/fixtures para esconder falha; EPI/MAX/stable intocados | CONFORME |
| 6 | CPython/Pyodide | F7/F9 | MP02 CPython aceito previamente; execução do mesmo contrato no Worker compilado com Pyodide/wheel real e VANT 6×2; não generalizar ao restante do domínio, somente escopo funcional | CONFORME |
| 7 | Schema/migração | F7/F9 | Nenhuma alteração schema/RPC/persistência pública / migração necessária | CONFORME |
| 8 | Evidências | F9 | Run/job, ZIP, CRC, hashes, manifesto, pins, roster, contadores e fixture; benchmark físico ainda não realizado; somente escopo funcional | CONFORME |
| 9 | Experimental | F7/F9 | Método somente privado; rota pública recusada, nenhum Automático, nenhuma afirmação de hardware/desempenho | CONFORME |
| 10 | Limitações | F9 | MP04 ciência/segunda referência e políticas/recursos; MP05 qualificação física; MP06 exposição condicionada; negativas preservadas e motivos tipados | CONFORME |

## 5. Parecer independente

Parecer F9: accepted

Commit SHA auditado: 7e30bfb998e2cd041166cef227cf7cdd170fd100.
Revisor independente: F9, distinto da frente produtora F7.
Data (UTC): 2026-12-24.

**Decisão:** aceitar somente os cinco blobs do candidato V5 e o gate real funcional privado MP03 em adaptador de software. MP04 deve executar qualificação científica independente por célula, confronto com referência Rust e Python f64, precisão, políticas, trajetórias, custos, memória e fallback antes de qualquer qualificação; MP05 requer desempenho físico, MP06 exposição experimental condicionada. Não autoriza promoção do Automático, publicação/estabilidade de motor produtivo, extrapolação aos perfis 12×4/20×8, fechamento I04B/MAX/EPI ou exit original da Fase 13. Atualização de estado e publicação são atribuições do Maestro.
