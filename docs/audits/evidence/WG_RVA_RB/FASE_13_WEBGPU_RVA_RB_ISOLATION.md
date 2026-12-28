# Diagnóstico local isolado RVB06 — passagem do crítico ao ator

**Escopo:** sintético, privado experimental, um perfil `0-B-lean`; não é execução de aceite, benchmark físico ou promoção do Automático. A3 permanece ND.

Base verificável: `54825068d7d738c429c54064101acd5a3c0f37d7`, manifesto A3 `467c7b095ecee1032f26980f1febfb5c6aea0bfd33952e95113d975c0118a9a9` (273 entradas). Gate histórico preservado e reexecutado offline 14/14. O diagnóstico deriva apenas o Worker observador para coletar motivos e callbacks fechados e usa a instrumentação opt-in F7; os demais bundles e fixtures gerados coincidem com A3. Nenhum resultado de celular utilizado.

## Ambiente e execução

- Chromium158.0.8127.0/SwiftShader real em Dedicated Worker seguro. Verificada a ausência inicial do adaptador antes de qualquer treino (GPU API presente, adaptador nulo). Recuperados cinco arquivos SwiftShader/ICD do pacote previamente cacheado, junto do mesmo executável; probe independente com flags originais passou software, secure, dedicated e fallback. Nenhuma guarda relaxada.
- Onze assets Pyodide conferidos pelo lock SHA256. Wheel construído do código atual, com normalização oficial (SHA256 `f52ce70850d6d4b3f2a051741b794148a86542b9d0d94334c7260c3c66e44977`). Worker de aplicação bundle SHA256 `bb6dd266125cd8fd52b8a3a706d5f8a8a4b484ad3a2ada3be7455bd1af5c11c4`. Dist mínimo de diagnóstico sem Rust/WASM (não usado pela composição WebGPU privada), não release/CI.
- F7 produtor original SHA256 `8be8e17626e16d7e9163c368614b79a240913a8a89047f97a298ef172f7178d2`; instrumentado `4274d45a3aa1d81eababe9f6a3d529ba6d3434462c9d9b3379512336cc289e68`; os únicos bundles alterados pelo diagnóstico foram o Worker observador `2c2a2b30d21b45ce8f43fb72fed115c0f09069ba2d4de206f27abe8a594b588e` e composição `cd3595099673704fc143b17cddafbac4e3a346d0b4f1ebab37ac46a28cc2f69d`.
- Um caso efetivo (seed0, B, lean), depois do probe de infraestrutura, executado com guarda intacta e observador histórico. A falha foi novamente `compose/rb_success_state`, após 41 boundaries e 40 atualizações do crítico; as verificações precedentes de fonte, contadores e limpeza não foram relaxadas. Recibo fechado SHA256 `96892eb8ca8a380a6f47c9bbbd30523aa0d555f0721524ce1b1bdbfac889e242`.

## Resultado local

| Campo | Observação |
| --- | --- |
| Etapa original do produtor | actor_init |
| Razão original | timeout |
| Pré-handoff iniciado/concluído | 1/1 |
| Época | 0 |
| Épocas treinadas/committed | 0/0 |
| Estado do ator | aborted |
| Callbacks actor boundary/progress iniciados/concluídos | 0/0 e 0/0 |
| Cleanup | sem falha |

Logo, o erro local ocorre durante inicialização do ator, antes da primeira época, não demonstra erro da função de perda, integração, gradiente ou callback. O motivo exato da A3 no Chromium151 permanece oculto no recibo histórico; a reprodução local com a mesma etiqueta não prova que foi idêntico.

A inspeção confirmou que o ator foi construído com `timeoutMs=opt.runTimeoutMs??30000`, usando esse limite em toda a inicialização serial dos 8 (lean) ou 10 (audit) pipelines RB mais score. A inicialização do crítico possui orçamento próprio de até 75 s em diagnóstico software; a lease passiva permite 75 s por await e o score suporta até 75 s. Investigação complementar sem treino deve distinguir tempo de compilação real de bloqueio e preservar limites de execução/ordem/cancelamento.

Nenhum treino do conjunto completo, nenhum teste móvel, nenhum aceite.

## Comprovação do gargalo e correção proposta

F7 compilou isoladamente os 9 pipelines lean no mesmo software, sem qualquer despacho, usando a fixture sintética graph90. F9 conferiu os hashes dos 8 shaders RB contra o preflight A3. Oito RB levaram 1,138 s; o score levou 61,440 s, dos quais 61,381 s em createComputePipelineAsync. Total 62,579 s: maior que o limite 30 s que hoje governa também a inicialização, menor que 75 s da inicialização software do crítico e do await da lease. O teste observou 9 pipelines, 16 buffers e limpeza; zero dispatches/submits/writes/maps. SHA256 do recibo experimental `4f13864dde186d55aecc0d907e7185084ced29ab70e9185d0c6bc7c156c34ab4`. Não é comparação de desempenho físico.

F7 separou initTimeoutMs de timeoutMs: ambos default30s; init explicitamente até75s apenas para diagnóstico software autorizado e reconhecido pelo source; execução/épocas até30s; lease75 intacta. Nenhuma alteração de WGSL, álgebra, buffers, ordem, amostras, tolerâncias ou critérios. A instrumentação opt-in inclui somente enum de fase/motivo/estado e contadores pequenos. F9 revisou os quatro arquivos (SHA256 abaixo), 189/189 testes WebGPU Node em cópia independente, TypeScript estrito e lint DOM205 aprovados. Testes rejeitam limites excedidos antes de claim/alocação, inicialização simulada após30s sob75s, timeout de época30s, default30s, timeout init75s, cancelamento, perda de dispositivo e ausência de publicação tardia.

| Arquivo | SHA256 |
| --- | --- |
| web/worker/optimal_webgpu_actor_vi_rb.ts | f5e54921500012de3ce68adbfd6c5dc23d1c07ff4cd4e90e3fbf67f45912f642 |
| web/worker/optimal_webgpu_rva_rb_session.ts | 5ade7e683afe5729f9f1b318d1a3f216206230d33905c4b4745f6688cfbd43f6 |
| tests/unit/f7/webgpu_actor_vi_rb.test.ts | a342c7cb1a3f94e82996fd37a07256657cef0a25e7890e0ad235b8ec98b29d39 |
| tests/unit/f7/webgpu_rva_rb_session.test.ts | 9be52aad1f73f7c3931c84d25fe0064356463e847907a02282e4f21bf7a9cf41 |

## Única reconfirmação local corrigida: PASS diagnóstico

Única lane corrigida, autorização do coordenador acolhida, sem gate principal. Exatos mesmos source/fixture/teacher e guardas de A3; duas derivações de bundle: composição `0c89381e5895f6d52cf83b9235b75db52c067144cf4137a051fbd8d4fd38c7d2`, Worker diagnóstico `08d10ab5cd082ed6af80809ad3b2676374a659f793ed9c0cbbbcbfa2b6791327`. Recibo local fechado 1011 B SHA256 `a7ec3cd8260cba324a24a2d754658f46bb8ebe38c83b44fa50dabb724999607a`: scope diagnostic_only, acceptance=false, stage lane_complete, success=true, native_actor_epochs=2.

O runner concluiu integralmente `run_lane` e `check_lane` histórico: 40 atualizações/41 boundaries do crítico, 2 épocas reais do ator, 48 tentativas de minibatch, 193 despachos/época (386 no total), 2 maps/copies/submits totais, 9 pipelines, 7 writes, 16.544 B de readback do ator; checks de relógio Adam (updates + skips = 48; clock = updates), hashes/checkpoints e identidade de teacher/source, hinge efetivo e B>0 nas duas épocas/R=0; transferência teacher única no mesmo dispositivo, zero uploads de teacher, 2 selos pré/pós; 1 device destruído, 13 buffers do ator criados/14 destruídos (inclui teacher transferido), 4/3 do handoff, reserva modelada 79.914.264 B. Guardas de admissão/recusas vivo e pós-fechamento preservadas. Não se afirmam valores particulares de relógio, updates ou skips, pois não persistidos no recibo compacto. Replay FP64 diagnóstico finito, não certificação de proximidade/gradiente auditado na lane lean.

Conclusão: causa local comprovada (tempo de compilação da inicialização), correção eliminou a falha integrada nesse perfil. **RVB06 permanece PENDING; A1/A2/A3 permanecem ND.** Chromium158 software local não substitui gate CI Chromium151, demais perfis/auditoria/negativos ou política de qualidade.

## Preparação prospectiva do gate A4 (sem execução)

Conjunto atômico de quatro arquivos F7 e sete ajustes F9 no manifesto, 273 caminhos (11 diferenças, 262 iguais a A3), reversões 11 A3 / 10 A2 / 8 A1 / 18 históricas, 252 históricos sem edição. F9 conferiu recompilação offline dos bundles e fixtures de todas as 11 lanes, e todos os bundles canário exatos, sem abrir navegador ou despachar cálculo. O manifesto A4 é SHA256 `b1056ccac74ed1d5f1a25d1256c259eec25f80f8d0dc3fdf5ea4aab59cadff2f`. Gate offline 17/17, F1/F6 341/341 agregados, F7 WebGPU 189/189, TS, governança 473/429/33, Ruff e formato estritos, DOM lint 205 positivos. Nenhum gate principal, execução CI ou novo aceite: A4 é somente candidato prospectivo, depende de autorização específica para execução única.
