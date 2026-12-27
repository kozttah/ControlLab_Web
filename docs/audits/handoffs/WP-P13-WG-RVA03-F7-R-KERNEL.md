# Parecer independente F9 — WP-P13-WG-RVA03-F7-R-KERNEL

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato revisados | Sim | Ator privado R-only 6→14→14→2, inputs F6/F1, p/m/v e clock residentes, sem RPC pública ou novo motor selecionável. | CONFORME |
| 2 | Status, diagnóstico e proveniência | Sim | Native worker rastreia seis passes lean, oito audit; cap, ordem, admissibilidade, hashes, progress/checkpoint e erro tipado. | CONFORME |
| 3 | Testes analíticos prévios | Sim | Oráculo F6, FD, tamanhos 1/62/64, masks/kink, saturação, skip-zero e Adam; F9 prereg e supplement congelados antes de native. | CONFORME |
| 4 | Confronto independente | Sim | RVA04 A1 real software, 48 minibatches auditados, três referências; duas checkpoints lean/audit bitwise iguais e 48 clocks por lane. | CONFORME |
| 5 | Ownership e expected values | Sim | Dois novos arquivos F7 apenas; F9 validação independente dos kernels, sem implementar candidato. V1 guardas e canários corrigidos antes de native. | CONFORME |
| 6 | CPython/Pyodide/TypeScript | Sim | Typecheck, 15 testes F7 locais, build, literal RVA04 RC0 e Dedicated Worker Chromium151/Pyodide com software adapter real. | CONFORME |
| 7 | Versão e migração de schema | Sim | Módulo privado aditivo, sem mudança de interfaces públicas, seleção de motor/Auto, stable, EPI ou releases. | CONFORME |
| 8 | Evidências e resultados | Sim | Blobs, manifesto, mesmo commit/tree de RVA04, run/artifact e recibo identificados abaixo. | CONFORME |
| 9 | Classificação experimental | Sim | R2 residente isolado, engineering e ciência local, não desempenho, hardware ou qualidade. | CONFORME |
| 10 | Limitações e falhas registradas | Sim | Cap−1, software default, stale/foreign/parallel, actual invalid packet×2/cancel/timeout/loss, rollback/canários; cleanup. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — integração e QA científica, não implementador F7.
- Commit SHA auditado: 375d61b5584c31e2a7c3dff2fbbf7353ae81ef62
- Tree auditada: 03cb3da562d6742648e4f38f637395ccc5ffdbdc
- Data (UTC): 2026-12-27
- Veredito F9: accepted
- Escopo: módulo privado F7 R-only 6→14→14→2, R2 treino isolado nativo WebGPU em Dedicated Worker Chromium software, teacher final stock Q01 seed0 congelado e dois epochs. Este handoff depende do aceite formal RVA04 para os mesmos blobs exatos, **antes da atualização de status RVA03**. Não aceita composição crítica→ator residente, R80 ou qualidade de política, outras perdas, hardware, desempenho físico, seleção Automático, UI ou produção.

## Identidade e execução literal

Arquivo F7 `web/worker/optimal_webgpu_actor_r.ts`: blob02a09d1452acbedb47fa28734c59582ab48e286a, 27.935 B SHA256 3148e95ae9514184a69e2e0c52178ddc3c9322b0e2307ae29fcb9a66160bf89d.
Arquivo F7 `tests/unit/f7/webgpu_actor_r.test.ts`: blob11c7616dcf7e7ea72d0e7b940229753f1b6ef63c, 13.181 B SHA256 e1b6bfb3bff38bba2cb22ada593fd59799cb7debcd29176864e9b28ca3d1fd5e.

F9 verificou remotamente exatos ambos blobs e 50/50 arquivos manifesto, cálculo SHA256 local→Git blob→conteúdo pinado remoto; main candidate 375d61b…, base 051e33c… com apenas 11 adições (2 F7,9 F9), stable 42a0811792c3f160f73b42e14dbf6de52f88e591 intacta. Manifesto a7852a5efaf3a90822e74b23ed4f13f1fdb4e6321c0aee4c273ad5d6c4d8390b. RVA01/F6 e RVA02/F1 previamente aceitos; pré-gate governança407/454/33, RVA04/RVA03 ambos intencionalmente PENDING enquanto executado o literal e, após o parecer RVA04 independente, Maestro pode aprovar primeiro RVA04, depois RVA03. Não se altera fonte avaliada para adaptar aceitação.

Literal WP RVA03:
```sh
python scripts/project_governance.py && npm --prefix web run typecheck && node --test tests/unit/f7/webgpu_actor_r.test.ts && npm --prefix web run build
```
Todos quatro comandos na mesma sequência normativa foram realmente executados e aprovados no literal ampliado RVA04: [run 52116840384](https://github.com/kozttah/ControlLab_Web/actions/runs/52116840384), job 161152320448, etapa5 RC0. Producer F7 e preflight do Maestro no candidato exato confirmaram previamente 15/15 Node, typecheck; gate CI log privado descartado deliberadamente, não atribuir contagem detalhada do log CI não retido. Typecheck e build efetivo precederam o gate do navegador; run sucesso também atesta source pin, locks, governança, format, Ruff, testes F1/F6 e F9 numeric, além de build de release verificado. Chromium151.0.7922.34 SwiftShader opt-in, actor bundle SHA a3360901a0e49561088cb8b226f545962d5133a03735051fc1a205b6120eed0c, release_manifest 099e742a5d9180fa8cca7fd3bc96ec72816862c463658e1f3ce21e01b0eb2fcd. A1 única execução sem retry ou retune. A execução local software de F7 anteriormente não conseguiu adapter antes de compile; transparência mantida, não foi creditada como native.

Dependência científica: parecer F9 RVA04 para este exato source/commit/tree, artifact17980075307 ZIP4286 B SHA256 468a7a5071b34547d08cf06c80114a2685096553be6081ae3a66b87305a1daa1, browser-receipt.json 12223 B SHA256 4cc40954e83d8cb39a46f63b04efdc9a29746e1e141049d373712766ee48200b. F9 baixou artifact, verificou hashes/metadata/log e reexecutou check_result exato do candidato com checagens adicionais de identidade, finitude e máximos numéricos; todas passaram. Consultar `docs/audits/handoffs/WP-P13-WG-RVA04-F9-REAL-R.md` para evidência completa, aceitação independente e limitações.

## Avaliação técnica do kernel

R regressão normalizada de ação gulosa do teacher congelado, não aprendizado por política ou GPI, peso R1 demais0, sem refinamento. 338 parâmetros ReLU/tanh. Input/ordem original do RNG, teacher stock 1536/1534/10782, critic stock final 40/960/81/66816/469422 e hash histórico b2c8e2ced530ac5085e3fc5cab179c333e688d657efd62e56b768e9619635210. Epoch com 23 minibatches64 + último62. Gradiente médio 2e/(2B), máscara ReLU estrita, derivada tanh, Adam0.001 β.9/.999 ε1e−8, correções de potência originais indexadas por clock do dispositivo. Per-pass: forward/VJP, reduce, decide, Adam, advance e pack; audit inclui witness pré/post. Decisor valida flag canônico 0/1 igual ao teste independente do gradiente; clock/offset/update/skip e finitude antes da atualização. Estado p/m/v reside GPU, nenhuma atualização host, sem readback por minibatch; tail e skip de gradiente zero, inclusive momentos já não nulos, obedecem dinâmica stock.

| Roster real duas epochs | Lean | Audit |
|---|---:|---:|
| Buffers / bytes alocados | 10 / 165264 | 12 / 1062864 |
| Pipelines / dispatches | 6 / 242 | 8 / 338 |
| Maps, copies, submits | 2 cada | 4 cada |
| H2D bytes / teacher uploads | 72064 / 1 | 72064 / 1 |
| D2H bytes | 10944 | 908544 |
| Adam clocks/updates | 48 | 48 |
| Reserva modelada bytes | 3088736 | 8474336 |

Observador native verificou ordem/IDs/dimensões de dispatch, writes/bytes, conteúdo mapeado real e checkpoint; audit replay separado, sem feedback no treino. Duas packs lean/audit bitwise iguais (c8d7252c…/f25e0f9b…) e network hashes iguais (159cb2dc…/b5370570…). 3.068 rows, 48 auditados, comparação raw64/representado64/ordered32 de mesmo snapshot dentro das tolerâncias pré-fixadas, nenhum filtro de linhas naturais. Máximos raw64 y1.532e−7, grad1.042e−7, p5.933e−8, m1.936e−8, v1.318e−10; máximo agregado todas métricas 4.769e−7, p95 rel1.052e−5. Zero sign disagreement nas três referências, 35 near kinks observados; full FP64 drift final2.314e−7 (não exige igualdade bitwise entre precisões). Loss FP64 .5711128417→.4831984797 e WebGPU .5711128116→.4831985235.

Caps e guardas: software default e cap−1 refusals; 2×3 recusas stale/foreign/parallel em cada lane. Actual native saturação loss4 e grad zero, clock3 skip1 mantendo p/m/v; kink masks 0/0/1 e erro2.981e−8. Cinco arms adversariais reais conservam primeiro checkpoint/clock24, segundo inválido não comitável: unknown_flag (D2D), nan_pack, cancel, timeout e dispositivo perdido. Cleanup verificado pós-snapshot; contadores buffersDestroyed 0 no snapshot antes de dispose não representam leak ou memória física medida. Nenhum PyProxy durante await.

## Disposição

Aceitar RVA03 somente após aceitação RVA04 formal e sem alterações nos blobs acima. O módulo privado passa ciência local R2 e engenharia software apenas; short actor-only stock diagnóstico completed_with_issues, **não** demonstra qualidade fechada, chegada/permanência, nem desempenho físico. Não promove produto/Auto, não reabre PH04, não mexe em stable/EPI/MEPI. RVA05/06 composição residente distinta e RVA07 R80/qualidade requerem próprio prereg e gate. Outras perdas e generalização de topologia/número de pontos ainda fora do escopo; reserva modelada não RAM real. Histórico preservado.
