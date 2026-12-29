# Handoff F7 — WP-P13-WG-RVC06-F7-C-RESIDENT

Base: main `aa76c1e99423d3c91b318d84bd72c8d985a21c93`, após aceite integral RVC05 A2. Entrega estrutural privada, Q01 sintético, sem execução native, treinamento qualificado, hardware, desempenho ou Auto. Nenhuma alteração fora de allowed_paths e nenhuma revisão F9 implícita.

## Composição e separação dos termos

Novo compositor `optimal_webgpu_actor_vi_rbc.ts` importa os componentes aceitos C rollout/scan e C term/score/VJP, sem editá-los. Preserva denominador atual Nvis de C e ordem canônica das visitas destacadas. No modo RBC, os kernels R/B originais avaliam as origens, reduzem antes de C reutilizar scratch, e os acumuladores R/B mantêm as duas contribuições separadas. O decide derivado apenas valida e contabiliza R/B, sem avançar clock ou Adam. No modo C, os três slots R/B/combined começam zerados por dispatch próprio e nenhuma avaliação R/B ocorre. Após C, o novo combine calcula (gR+gB)+gC na ordem FP32, norma, flag e clock; zero combinado não atualiza p/m/v/clock. A única chamada a Adam e advance por tentativa usa os shaders históricos literalmente, correções de bias por clock efetivo e guard sticky. Zero de visita, erro, incerteza, loss, cancelamento ou pack inválido impedem publicação do checkpoint daquela época. Não há retropropagação nas visitas, teacher para C, gradiente host, ou atualização do crítico.

Splices do código gerado privativamente, não edição de qualquer arquivo antigo: em R VJP, mode==2u -> mode==4u; em witness R/B, `let a=position*168u;` -> slot local `(atomicLoad(&pr[5])%2u)*block+j*168u`; no decide R/B, adesão apenas tag 4, dois loops de métricas de k=2 a 5 para excluir objetivos/normas combinados (calculados depois de C); troca incremento de clock pela limpeza da flag R/B após verificação. Actor Adam/advance, R/B forward, reduce e demais corpo VJP originais preservados em memória. F9 pode conferir strings e identidade dos módulos antigos. C-only e RBC possuem a mesma rede/clock, teacher transferido uma vez por nova marca C privada que consome a capability nativa uma única vez no device/lease original.

## Reserva e testemunhas

Inventário nomeado exatamente F1 RVC02, importado/verificado na sessão antes de abrir source e de novo sob limites reais. Python F1 independente e cálculo TS concordam:

| seed | lean B | audit B | device actor lean/audit B |
|---|---:|---:|---:|
| 0 | 80.465.592 | 100.406.328 | 388.180 / 3.711.636 |
| 9 | 80.466.072 | 100.406.808 | 388.220 / 3.711.676 |

Cap 100.663.296 B, cap−1 da reserva exata rejeitado; modelo e física emprestados read-only, source e handoff permanecem vivos. Host modelado 4×device + 2 MiB, mais 2 MiB history, e capacidade de witness em disco 24×1.661.728 B (39.881.472 B no total das duas épocas), não RSS. Audit storage e staging de dois minibatches cada, 1.661.728 B por bloco. A cada dois minibatches, mapa/sha256 e callback de spool obrigatório com ACK; apenas um bloco sai por vez. O callback recebe uma cópia e nenhum dado seu é usado pelo cálculo. A responsabilidade do harness F9 é gravar em spool bounded e liberar cada bloco antes de ACK; não reter todos em RAM. Lean: nenhum mapa durante os minibatches, só pack ao fim da época. Audit: 12 mapas de bloco + um pack por época, nenhum mapa por minibatch nem retorno de valores ao treino; clear de padding no GPU (64 grupos com stride 4096). O bloco tem dois slots de 207716 words: 64*168 rows RB, 1024*189 visits C, 3428 words batch (48 header e 10P). Header: preclock, postclock, n, offset, flag, loss, norm, error; words 8..30 correspondem pr15..37, words 31..46 pr40..55, word47 zero. Em seguida p/m/v anterior(3P), posterior(3P), combinado/R/B/C(4P). Visits são compactadas em rank e incluem registro rollout(21)+termo(168); slots inúteis zerados. R/B inexistente C-only canonicamente zero. Verificação estrutural host confere ordem, flags, pre/post chain, termos combinados exatos e padding antes de enviar ao sink; F9 deve comparar matemáticas raw independentemente.

## Sessão

Novo `optimal_webgpu_rva_c_session.ts` segue contrato Python RVC02, checa descriptor, layout, identity, cap, input hashes, order, pack, grad hashes e digest de cada bloco. Usa source u40 próprio, consumeFinalTeacherRB (capacidade de leitura existente, sem publicar alias) e ResidentCHandoff (capacidade C privada); source seal pre/post mantém hashes exatos. Commit da segunda época fica staged até post-seal. Proxies Pyodide (inclusive tupla de digests criada para Python) rastreados e destruídos antes do await. Abort/fail/export/close preservam a última época confirmada. Nenhuma rota pública. Leaf actor não publica status final: estado canônico vem do F1.

## Evidência estrutural e limites

Mocks de dispositivo exercitam explicitamente oito perfis (2 seeds × 2 modos × lean/audit), duas épocas naturais, 24 chamadas de Adam/advance/rollout/finish por época, skip de grad zero sem alterações, transferência única, ausência de uploads teacher e maps esperados. Adversários: cap−1, ticket duplicado/stale, perda, cancel, pack inválido, incerteza, witness inválido, alocação/compilação parcial, zero visita e cancelamento exato entre três termos. São testes de estrutura e protocolo, NÃO simulação da matemática WGSL. Testes sessão cross-check do inventário e preflight em 8 perfis, diagnóstico fechado e caminho de source/postseal; não treinam crítico native. A F9 da etapa RVC07 executará Q01 original, comparador e faults nativos prospectivamente, inclusive referência FP64/FP32, auditoria per-term/ordem/flags/Adam, sem relaxar critérios. Não inferir speed, qualidade ou hardware dos mocks.

Literal do WP em ambiente lockado local: `python scripts/project_governance.py && node --test tests/unit/f7/*webgpu*test.ts && npm --prefix web run typecheck && npm --prefix web run build`. Base 436/480/33. Python padrão inicialmente sem build; repetição com venv existente e Rust oficial 1.100.1 sem modificar lock ou fontes. Resultado final será acompanhado pelo Maestro/F9 dos logs.

## Checklist produtor — Apêndice E

1. ABI privada C/F1 preservada, sem schema/rotas públicas.
2. Flags, erros e progress sticky, loss/cancel e source seal preservados.
3. Testes mock positivos e negativos, prova de composição FP32 na ordem R,B,C e denominador Nvis.
4. Reuso oráculo C aceito sem alteração; F9 independente a seguir (native apenas RVC07).
5. Somente 5 paths autorizados novos, aceites e pins anteriores intactos.
6. Testes Node/TypeScript/wheel/WASM locais; sem claim de Worker native nesta etapa.
7. Sem schema público ou migração.
8. Inventário F1 cross-check, logs e testes estruturais; sem benchmark.
9. Experimental privado; sem Auto, produto, GPI, EPI, D/E, stable, dados de dispositivos.
10. Zero visita/erro/uncertain recusa, sem publicação parcial, recurso de transferência e cleanup verificados estruturalmente.

Solicita parecer F9 independente. Nenhum commit, push, native ou alteração de estado do projeto realizado por F7.
