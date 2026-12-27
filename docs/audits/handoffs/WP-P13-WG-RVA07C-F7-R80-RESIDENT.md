# Parecer independente F9 — WP-P13-WG-RVA07C-F7-R80-RESIDENT

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato revisados | Sim | Capability privada R80 distinta; mesmos kernels, source e compactor. | CONFORME |
| 2 | Status, diagnóstico e proveniência | Sim | Six seed roster, exact per-epoch clocks, scoped timeouts and sticky failure. | CONFORME |
| 3 | Testes prévios | Sim | 111/111 literal F9 e 148/148 unidade F7; both dynamic row shapes. | CONFORME |
| 4 | Confronto independente | Sim | Nine blobs remote, six byte-exact inverses, code and mock checks. | CONFORME |
| 5 | Ownership e expected values | Sim | Nove authorized paths, R2 original limits and algorithms preserved. | CONFORME |
| 6 | Worker e build | Sim estrutural | Typecheck and exact remote static-release build step 7 success. | CONFORME |
| 7 | Schema e migração | Sim | Separate private capability and same-device transfer; bounded memory/stream. | CONFORME |
| 8 | Evidência e resultados | Sim | Assessed commit/tree, exact diff and CI evidence below. | CONFORME |
| 9 | Classificação experimental | Sim | Engineering only, no actual R80 training/quality or physical speed. | CONFORME |
| 10 | Limitações e falhas | Sim | Final native gate distinct, prior failures retained; global CI not declared green. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — integração e QA científica.
- Commit SHA auditado: 64ff08f5b56d06f7d4aa862699e66cf893e422fb
- Tree auditada: 61553393cb45890686893a89eba5f3f694fd7c57
- Data (UTC): 2026-12-27
- Veredito F9: accepted
- Escopo: execução estrutural privada R80 F7; novos wrappers e seams delimitadas, testes simulados e build. Não attestation GPU, treino efetivo R80, qualidade final, tempo, memória física, Auto, produção, PH04, stable, EPI/MEPI.

## Fonte, revisão e limites

Planejamento prospectivo R80 aceito, A e B aceitos antes deste pacote. F9 verificou os nove blobs remotos contra bytes locais exatos; state 462/418/33 preservado durante pin. SHA256:
- `web/worker/optimal_webgpu_rva_r80_session.ts`: f3db4f33cf825756ad1da313a78dda266b1c8d68d3dcc31d087c93ea6093f3a4 (blob f25e35436dfe7b7a477f2ed05cd7fc1060df108f)
- `web/worker/optimal_webgpu_rva_r80_handoff.ts`: 895d5384fa41088b803e404711040922629687d6848c1df399a1e72f1ba9c5b2 (blob 5bffbfbbc465def2541e74a4d0d858a85f77018d)
- `web/worker/optimal_webgpu_rva_actor_handoff.ts`: dfa9f5db0c03ec9b89b26e5420275d17c0d0e303858164d3ff6b90b063d1738f (blob 74815beccc541776f992d9b97d12d64157f1feff)
- `web/worker/optimal_webgpu_actor_r.ts`: d0d886f27e19fd000df535b611856d07ee6b0e62ab6a0e5bd68a2039403f3efe (blob 24810ab8176399e070d2d589f8be41f33d5bd59d)
- `web/worker/optimal_webgpu_rvi_selective_train.ts`: 8ddc779b5210b2151be7d6d37929d74965e786ccdc7c99dbf4bc439a094832d6 (blob 8d2c89675212d4969f46e150a30d9247039aa467)
- `web/worker/optimal_webgpu_rvi_selective_train_session.ts`: 45b40dc87ec459f638f99aa86a6504001e55ad308073dbd9d4a96877d84aec7b (blob cd2a28bbcfcf4a7631e8880d5f8c88ce3ff0d7ce)
- `tests/unit/f7/webgpu_actor_r80_session.test.ts`: 9fa66c5cccb41381d46e77bade33571a9a2f63015237c96f26609a98f91df1c6 (blob 2c570bd196eccb2f9da455695d984f91aa6c5f7b)
- `tests/unit/f7/webgpu_actor_r_session.test.ts`: 286361abd0948b18f48c034d5ecfb188d1869ae51b37a7a1ed3c65b9987911b1 (blob b88728c237c54d433ea3f5e64cd064c23e8d6e19)
- `tests/unit/f7/webgpu_rvi_physical_session.test.ts`: 306ca8fac7687f3027e9ecaf129c11f95d25463e9c22b18b42dd415d30ad4791 (blob 55aad5637af40d667911a1164039413901599336)

Reverse sidecar do produtor SHA256 cf3dbb600231a22a46d837db92c07cfbc1ff2d13a5e0f046a831e72a296b26fd. F9 aplicou as seis inversões de bytes de 3/1/10/16/1/2 spans contra os pins exatos A3: source selective train/session, actor/handoff, testes históricos physical/actor session. R2 1534/2/48, lease 75s, shaders matemática e clock/skip preservados. Novo profile R80 exclusivamente {0,9,17,7,23,41}; 1534/1535, tail62/63, 24 batches cada, 80 epochs, máximo1920 tentativas. Same-device one-shot compactor teacher read-only sem COPY_DST, zero upload do teacher; 2 pipelines/3 dispatches/2 submits/2 maps/10 copies, pre/post witness e final staged até selo. Native R80 actor shares same shader; 241 writes e 80 lean maps em mock, audit160 maps; order+checkpoint por epoch, sem CPU optimizer ou readback por minibatch. Cap modelada 96MiB; totals 79,128,096/84,513,696 B e 79,128,576/84,515,904 B; uma auditoria 448800/448944 B em voo. Fonte e ator têm runTimeoutMs <=30s, init <=75s, lease novo finito 6300000ms, per-await <=75s, sticky timeout/cancel/loss, sem mudar lease R2. Retém último checkpoint próprio; final80 somente após postseal, source/factory/capacity guards e cleanup. Sem claim real hardware.

## Literal independente

```sh
python scripts/project_governance.py && node --test tests/unit/f7/webgpu_actor_r80_session.test.ts tests/unit/f7/webgpu_actor_r_session.test.ts tests/unit/f7/webgpu_actor_r.test.ts tests/unit/f7/webgpu_rvi_selective_train.test.ts tests/unit/f7/webgpu_rvi_selective.test.ts tests/unit/f7/webgpu_rvi_critic.test.ts tests/unit/f7/webgpu_rvi_kernel_async.test.ts tests/unit/f7/webgpu_rvi_physical_session.test.ts && npm --prefix web run typecheck && npm --prefix web run build
```

F9 executou independentemente 111/111 unitários do literal e typecheck em overlay de bytes exatos; Maestro repetiu 111/111, governance e typecheck PASS. F7 produtor 148/148 testes WebGPU e typecheck. Build local não executado até fim devido ausência de cargo; **o literal npm --prefix web run build foi executado e concluído com sucesso no candidato exato** pelo CI push run 52157415513 job E 161282199754, step 7 Build complete static release, independently confirmed completed/success pela API de steps. O workflow CI instala wasm32-unknown-unknown, npm ci e executa exatamente npm --prefix web run build com pipefail. Step 8 ainda em andamento na checagem; não declarar E final ou CI global green; A static falhou, não atribuir. Aceite de build não equivale a execução do shader R80 nativo.

## Disposição

Aceite F9 exclusivamente do pacote produtor C de engineering/ABI privado. Gate R80 real independente deve utilizar fonte pinada e regressão histórica, mesma matemática, professor original congelado, lean/audit e comparações CPU/GPU por snapshot, qualidade com atores reais em pilots e depois heldouts somente se todos pilotos aceitos. Nenhuma execução/qualidade R80 observada até este parecer; sem promoções. Preservar históricos e dois manifestos ancestrais. Nenhuma reexecução ou publicação pelo F9.
