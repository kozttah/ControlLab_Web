# Parecer independente F9 — WP-P13-WG-RVA04-F9-REAL-R

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato revisados | Sim | Módulo privado R-only e sessão F1, crítico Q01 congelado de estoque, inputs e permissões de sessão exatos, sem RPC público. | CONFORME |
| 2 | Status, diagnóstico e proveniência | Sim | Worker real, identidade software opt-in, trilha de GPU nativa, checkpoint/ordens/teacher e hashes audit/lean; recusa de software por default e cap−1. | CONFORME |
| 3 | Testes analíticos prévios | Sim | Pré-registro e suplementos antes de execução nativa; F6 FD, referência stock e três precisões, testes zero/momento, kink, saturação e falhas. | CONFORME |
| 4 | Confronto independente | Sim | 48 minibatches nativos auditados em mesmos snapshots, referências raw64/representado64/ordered32, Native trace independente, lean bitwise igual ao audit em dois checkpoints. | CONFORME |
| 5 | Ownership e expected values | Sim | F7 dois arquivos; F9 nove arquivos exclusivos de teste/workflow, sem código candidato. F1/F6 anteriormente aceitos; F9 não implementou shader/Adam candidato. | CONFORME |
| 6 | CPython/Pyodide e Worker | Sim | Literal F6/F1, typecheck/build/Node e Chromium151 SwiftShader Dedicated Worker com Pyodide real e sessão F1; recibo científico do job exato RC0. | CONFORME |
| 7 | Versão e migração de schema | Sim | Sem alteração do produto, rotas públicas, histórico, stable ou Auto; saída experimental sanitizada. | CONFORME |
| 8 | Evidências e resultados | Sim | Commit/tree/50 pins, run e artifact exatos, verificação local independente do recibo e das métricas abaixo. | CONFORME |
| 9 | Classificação experimental | Sim | Treino R2 isolado stock frozen teacher, ciência local e engenharia software; não composto, não hardware, não desempenho, não qualidade. | CONFORME |
| 10 | Limitações e falhas registradas | Sim | Cinco falhas reais verificadas com rollback, seis recusas estruturais por lane, canários materiais, diagnóstico actor-only completed_with_issues; nenhuma promoção. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — integração e QA científica.
- Commit SHA auditado: 375d61b5584c31e2a7c3dff2fbbf7353ae81ef62
- Tree auditada: 03cb3da562d6742648e4f38f637395ccc5ffdbdc
- Data (UTC): 2026-12-27
- Veredito F9: accepted
- Escopo: aceitação científica e de engenharia **R2 isolado**, ator R-only WebGPU software, crítico final stock Q01 seed0 congelado, duas épocas, 48 passos Adam em cada lane. Não equivale a composição crítica→ator, política de qualidade, desempenho físico, PH04, Automático, UI ou produto.

## Identidade, origem e literal

Antes de execução F9 consultou remotamente main/stable e compareu base 051e33c851f8298e2914739eab594005d8d88c56→candidato: 1 commit adiante, 0 atrás, exatamente 11 adições (F7 dois arquivos; F9 nove). Todos 11 blobs Git correspondem aos candidatos congelados. F9 revalidou **50/50** caminhos do manifesto por SHA256 local, hash Git calculado independentemente e blob remoto no commit exato. A árvore verificada pelo Maestro integra o pin literal do workflow; stable histórico 42a0811792c3f160f73b42e14dbf6de52f88e591 permaneceu intacto. Governança pré-gate 407/454/33; RVA01/02, RVT05 e PH03 aceitos; RVA03/04 e PH04 pendentes. PREREG original SHA256 fbb626b793b7dd322306d5f90c288568d495d7e44e7324afef0d55f132f343ba, suplemento c7f7b5f3da4c3155725028099d0e013075a21311ad61d42ddec92dde98249ba0; sem saída nativa antes do congelamento e sem alterações depois.

- Manifesto SHA256 a7852a5efaf3a90822e74b23ed4f13f1fdb4e6321c0aee4c273ad5d6c4d8390b, blob7571ee54365b5292537c4ecc09df22daf84491f6; workflow SHA c21e737b74b66df21bfef14b956fc1033c09b584da29095d582e554355cd7565.
- F7 kernel Git02a09d1452acbedb47fa28734c59582ab48e286a, SHA3148e95ae9514184a69e2e0c52178ddc3c9322b0e2307ae29fcb9a66160bf89d. Node tests Git11c7616dcf7e7ea72d0e7b940229753f1b6ef63c SHAe1b6bfb3bff38bba2cb22ada593fd59799cb7debcd29176864e9b28ca3d1fd5e.
- F9 browser Git e84900570ef6165ca4d30627866f2ac6208dfa93, native observer b28dd9ffb4a381c74aeaa56ca022fdf00736aa94, numeric 7aa04a133007e849b6d9e5553d80af12050fdc09, worker 427a8e14e8ff1925e44fededfddba91b67546072, independent stock reference 3109498590800c766cba136b252053f827f1a9f2.

A1 única execução manual, [run 52116840384](https://github.com/kozttah/ControlLab_Web/actions/runs/52116840384), job 161152320448: todos os passos concluídos com success, inclusive literal e upload. F9 verificou logs do job: pin de commit/tree e manifesto, lockfiles, dependências, browser Chromium, Rust target wasm32, npm ci, governança, formato, Ruff, numeric 9 testes e extração do literal do PROJECT_STATE.json (sem substituição); resultado RC0:
```sh
python scripts/project_governance.py && python -m pytest -q tests/unit/f6/test_webgpu_rva_reference.py && python -m pytest -q tests/unit/f1/test_optimal_webgpu_rva_session.py && npm --prefix web run typecheck && node --test tests/unit/f7/webgpu_actor_r.test.ts && npm --prefix web run build && RVA_R_RECEIPT=/tmp/wg-rva-r-receipt.json timeout 300s python tests/performance/webgpu_rva_actor/browser_gate.py
```
O log privado foi deliberadamente descartado; preflight local separado 14/14 F6, 52/52 F1, 15/15 F7, 9/9 F9 numeric, typecheck e format/lint, não confundir com contagens de log retido CI. A1 nenhuma segunda tentativa, retune, relaxamento ou redução. Etapa literal inclui build/manifesto de release e execução em browser real, não medição de tempo. Chromium151.0.7922.34 software; release_manifest SHA099e742a5d9180fa8cca7fd3bc96ec72816862c463658e1f3ce21e01b0eb2fcd; actor bundle a3360901a0e49561088cb8b226f545962d5133a03735051fc1a205b6120eed0c; fixture pack 7f3bab734f68968fa4e8f48832971cb3ed4aeccfbe1806f93f3c08886be5bb6f.

Artifact 17980075307, 4.286 B ZIP SHA256 468a7a5071b34547d08cf06c80114a2685096553be6081ae3a66b87305a1daa1 conferido no download independente e metadata/log; contém somente status.json e browser-receipt.json, este 12.223 B SHA256 4cc40954e83d8cb39a46f63b04efdc9a29746e1e141049d373712766ee48200b. F9 reexecutou localmente o `check_result` exato sobre esse recibo, comparou identidade fonte/árvore/manifesto e hashes originais teacher; todos os máximos de métricas finitos e inferiores a atol1e−5, p95 relativos abaixo de rtol1e−4 (checagem agregada suplementar). Todos os testes same-snapshot por coordenada, que precedem a geração de recibo, passaram. O recibo não contém arrays brutos, tokens, logs, ou localizador privado; não é certificação criptográfica do dispositivo, e não se afirma inspeção pós-hoc de arrays ausentes.

## Ciência e trabalho numérico

Crítico CPU stock efetivo em Pyodide: 40 updates, 960 Adam clocks, 81 teachers, 66.816 origens, 469.422 candidatos; hash histórico b2c8e2ced530ac5085e3fc5cab179c333e688d657efd62e56b768e9619635210. Teacher fresco 1.536 origens, 1.534 ativos e 10.782 candidatos; active hash ee08f07c3063e0970bc88927dc6f967279ab5cac0a5a15ab5ba8a6c5a213668c, teacher64 850a5e925c99eab8ee151adec63d6d2e076162264a627c2c29801e2b0d07290a e teacher32 353efcf17c447a5b2f95f902e83e2065b6a4f195848fccd025b3c4fd03196344, ordens c8944dcb72ce5558b7f1c32c749f24000d9ead0adcd0bd2951714b5a6e0588ff, init64 991d253d6b084d28e14b0f2e3f17572d5f56d22ce15af1b20dc07d11b34ee5f4, init32 f730369b47092aa89976dac744c4055f65e7bff281f3071796e16b916ae7c681: exatamente IDs de preflight CPU do mesmo runtime. Rede 6→14→14→2 ReLU/tanh, 338 params, derivação R=1/B=C=D=E=0, 2 epochs, refinamento0; cada epoch 23×64+62, 24 updates não nulos, 48 clock, nenhuma exclusão; sem feedback do oráculo ou das trajetórias para treino.

| Métrica por epoch | Stock FP64 | WebGPU |
|---|---:|---:|
| R loss 1 | 0.5711128417030003 | 0.5711128115653992 |
| R loss 2 | 0.48319847968140994 | 0.48319852352142334 |
| norma gradiente 1 | 0.5476410424031312 | 0.5476410984992981 |
| norma gradiente 2 | 0.45463699043466627 | 0.4546370804309845 |

Auditoria sobre snapshots reais: todos os 3.068 rows e 48 minibatches, perdas por row, batch e epoch, outputs, preativações, masks, VJP, gradientes, p/m/v pré e pós, relógio e último gradiente/loss/norm coerentes com checkpoint efetivo. Máximos absolutos entre duas epochs:

| Métrica | Raw64 | Representado64 | Ordered32 |
|---|---:|---:|---:|
| Saída y | 1.5313e−7 | 1.5749e−7 | 1.7882e−7 |
| Gradiente | 1.0417e−7 | 1.0315e−7 | 5.9605e−8 |
| Peso p pós-step | 5.9325e−8 | 5.9323e−8 | 5.9605e−8 |
| Momento m | 1.9358e−8 | 1.9394e−8 | 1.4902e−8 |
| Variância v | 1.3174e−10 | 1.3178e−10 | 1.1642e−10 |
| Loss batch | 2.4311e−7 | 2.4524e−7 | 2.3842e−7 |
| Loss row | 2.8389e−7 | 2.9520e−7 | 4.7684e−7 |

Maior p95 relativo sobre todas as métricas 1.051416e−5 (ordered32 y). Near-kinks 20+15, menor margem observada1.3120472431182861e−5; **zero** diferenças de masks nas três referências, inclusive próximas. Nenhuma linha excluída ou seletivamente corrigida. Drift final da trajetória de parâmetros full FP64 (não replay same-snapshot) 2.3133945825648539e−7. Curto diagnóstico stock actor-only completed_with_issues; **não** prova qualidade nem permanência. Sem exigir igualdade bitwise entre FP64 e WebGPU.

## Execução, memória, observador e lifecycle

| Contagem nativa cumulativa, duas epochs | Lean | Audit |
|---|---:|---:|
| Buffer allocations (bytes) | 10 / 165264 | 12 / 1062864 |
| Reserva modelada (bytes) | 3088736 | 8474336 |
| Pipelines | 6 | 8 |
| Dispatches | 242 | 338 |
| Submits/maps/copies | 2/2/2 | 4/4/4 |
| H2D (bytes; writes) | 72064; 8 | 72064; 8 |
| D2H / copies (bytes) | 10944 | 908544 |
| Teacher uploads | 1 | 1 |
| Epochs / batches / Adam updates | 2/48/48 | 2/48/48 |
| Auditoria readbacks | 0 | 2 |

Reserva modelada não RSS/PSS/GPU RAM física. Native observer intercepta efetivamente APIs GPU, IDs, ordem de binding, escrita/hash bytes, dimensões/ordem dispatcher, map/range/unmap reais, e associa checkpoint/audit bytes aos digests da sessão. A rota lean não tem readback por minibatch; um pack5472B por epoch. O audit acrescenta witness448800B por epoch, separado do treino. Sem atualização de parâmetros ou regressão host; teacher/estado inicial uploads apenas inicialmente, ordem/progresso/correções Adam por epoch (6392B). Audit vs lean: packs de ambas epochs idênticos bitwise, respectivamente c8d7252c2fbaa48a44ecad1a49b4327694a1c253e9a04ac84c9b0dc057dbb885 e f25e0f9bbd1e0eb0d7c05efa37b5e5fc92c5d5fc1714748ffa0d21c730f88ff6, network hashes 159cb2dc6fd922aa8a3eed73cbada1da998f3550010825a7df023b607686bcad e b537057073c7bb7b67b0b643332e5b5b9d7ea6b0f7f94364b2d9d898c5176d89. Audit digest nativo e commit F1 coincidem em ambos: 7872dbac263f18fd321b2dcd642155157126822a2846db00f976257625bfce9a e b8337dec54e3b401130feea94b98de0d9601a610f21c37a133bedbb6f03bdf82. Distinção de digest de sessão entre audit e lean esperada. Contadores snapshot antes de dispose (buffersDestroyed=0 no snapshot); cleanup posterior observado na rotina native, registry empty e receipt cleanup true, não inferir destruição desses contadores pré-dispose.

Admissão software-default e cap−1 recusados antes da rota treinável; stale/foreign/parallel rejeitados em cada epoch de ambas lanes, prior intacto. Sonda real saturada loss4/gradiente todo zero, clock3, skip1 e estado p/m/v anterior intacto. Sonda kink real máscaras [0,0,1], erro2.9802321221961137e−8, clock1. Ambas com witness native efetivo. Cinco arms independentes: first epoch own valid clock24, second unknown_flag (cópia D2D real), nan_pack (mutação witness mapeado), cancel, timeout e device loss, cada uma retorna erro tipado esperado, conserva epoch1/clock24 e não publica segundo checkpoint parcial. Nenhuma falha mascarada, sem passagem de PyProxy por await, cleanup buffers/device e registro F1 observado. Os caminhos adversariais e diagnóstico não são crédito de desempenho.

## Disposição

Aceite RVA04 **exclusivo** ao source auditado antes de qualquer alteração, ciência e engenharia software R2 isolado. Habilita revisão/aceite formal separado RVA03 F7 somente com blobs exatos acima e gate literal correspondente. A próxima composição RVA05/06 precisa provar crítico GPU final realmente residente e teacher sem roundtrip CPU, identidade de buffer/dispositivo, reserva combinada, guarda, rollback, e regressão/Adam nativos sob pré-registro próprio. R80 sem retune e qualidade closed-loop actor-only são gate RVA07 posterior. B/C/D/E, integração de ator com crítico, hardware/speed, Auto/preview/produção, alterações EPI/MEPI, stable e PH04 continuam fora do aceite. Histórico e tolerâncias originais preservados.
