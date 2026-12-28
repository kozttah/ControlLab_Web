# Handoff independente F9 — WP-P13-WG-RVB05-F7-RB-RESIDENT

Candidato remoto PENDING `76d714506443ec6e0835625544328e1f1d863de5`, árvore `74d2d751b34e42aeed7ee780f891b980a59da21b`, base aceita RVB04 `a711430dc8e35951e0b529954a47ac3c4a60bdf2`. Os quatro blobs foram consultados independentemente no commit remoto e a árvore reconstruída sobre a base exata. Nenhuma alteração dos arquivos históricos ou produto.

## Checklist do Apêndice E

| Item | Critério | Aplicabilidade | Evidência independente F9 | Disposição |
|---:|---|---|---|---|
| 1 | API e contrato | Sim | Nova sessão privada trainPrivateRVARB, B/RB Q01 seed0/9, natural duas épocas, ABI 8272 B/row168/batch3066. | CONFORME |
| 2 | Diagnóstico/proveniência | Sim | Handoff capability RB distinto via WeakMap e one-shot ownership original; lease próprio u40/960, seed/device/hash, fonte imutável, pre/postseal. | CONFORME |
| 3 | Testes | Sim | 181/181 Node independentes, onze novos de inventário, ABI, nonzero/canonical zero, invalidez, ownership, cancel/loss/atomicidade; typecheck. | CONFORME |
| 4 | Matemática | Sim, revisão estrutural | Uma forward por linha, ativação cacheada na memória já reservada; VJPs R e B separados, hinge estrito físico, soma FP32 original, Adam/advance stock sem mudança. | CONFORME |
| 5 | Ownership | Sim | Quatro novos paths permitidos e 4/4 blobs remotos confirmados; histórico byte-exato, nenhuma rota pública, nem código produtor alterado pela F9. | CONFORME |
| 6 | Worker/build | Sim, estrutural | Build completo release no CI exact; local TypeScript/Node/esbuild. Mocks não atestam execução native Shader/Worker. | CONFORME |
| 7 | Schema/migração | Não | DTO público e motor padrão intocados. | N/A |
| 8 | Logs/resultados | Sim | Governance473/428/33, Node181/181, build CI, reserva/ABI revisadas; ressalvas A/D/G históricas. | CONFORME |
| 9 | Experimental | Sim | Contadores e reserva prospectivos somente; nenhum resultado de velocidade/memória medida ou qualidade. | CONFORME |
| 10 | Limitações | Sim | Epoch2 staged até postseal; guard4 recusa tipada, invalid pack/cancel/loss retêm último commit; RVB06 independente ainda deve testar native 8 células, 3 negativas separadas e canários. | CONFORME |

## Identidades das fontes

| Path | SHA256 | Git blob |
|---|---|---|
| web/worker/optimal_webgpu_actor_vi_rb.ts | `c1113457f09d1ff9f23e8363151d8107d9110eeb26ce534190bc0aae3bd9bd32` | `43241d993340ae7edd0d8af98869e71d79d452b8` |
| web/worker/optimal_webgpu_rva_rb_session.ts | `8be8e17626e16d7e9163c368614b79a240913a8a89047f97a298ef172f7178d2` | `c130b5de792dca8cc51b949dfa00f4a7239202e7` |
| tests/unit/f7/webgpu_actor_vi_rb.test.ts | `1a026beb3819b65396ece0c5976bb662fab37b79ac61e90b9d897175afc5bcdf` | `41825ff96408893ea52050eb28cc78d37f12ae2b` |
| tests/unit/f7/webgpu_rva_rb_session.test.ts | `de2395b31158cc5c7196ae2a2c535d5079fd01e154e5b42ba60b57ebbfaf7906` | `cf482f4f428052cbab00283ae4088fd4c40d248a` |

## Revisão independente

A F9 reconcilia o contrato F1 RVB02 e a fonte score RVB03/RVB04 com a implementação. O handoff original é composto por wrapper com lease RB e ticket distinto, valida seed/device/hash/lifetime antes de consumir; teacher transferido uma vez, score usa model e physics emprestados somente leitura. Não há reupload CPU de teacher ou parâmetros do crítico, nenhuma nova device no ator, nem fallback numérico. O score de ação arbitrária não é substituído pelo teacher. O forward único guarda ativações/ações e escala física em rowGR/rowGB, sem novos buffers. A perda R (RB apenas) é MSE normalizada por 2n, B é max(q_actor−q_teacher,0)/n com hinge estrito e VJP de ação física vezes semiamplitude. B-only preserva zeros canônicos de R. A estrutura permite canário de semiamplitudes físicas não unitárias sem admitir novo perfil de sessão. O reduce soma separadamente R e B e depois em FP32, decide um flag combinado, Adam e advance são fonte stock exata, um clock por minibatch não zero. Guard incerto status4 recusa via RVSPUncertain e não publica atualização. Nenhuma alegação de concordância numérica nativa nesta etapa.

Inventário exato F1: 296.292/296.332 B lean e 2.946.660/2.948.044 B audit incluindo teacher transferido; reserva combinada modelada 79.914.264/79.914.744 B lean e95.816.472/95.825.016 B audit, <96MiB. Sem inferência de RSS. Actor alloc próprio 13/15 buffers, destrói14/16 com teacher; handoff e source limpam seus próprios. Por epoch 24 batches, 193/241 dispatches lean/audit, upload ordem+160+192, pack8272 em uma submissão e mapa, audit opcional em segunda. Não há readback por lote. Pack6P+40, witness168 por linha e24+9P por minibatch; 1.325.184/1.325.856 B audit por epoch. Segundo epoch em staging só é promovido após witness postseal idêntico, close/fault retêm o próprio checkpoint anterior, F1 valida de forma independente. O gate native de confirmação dessas contagens e matemática é RVB06, não se confunde com testes estruturais.

## Literal e CI

```sh
python scripts/project_governance.py && node --test tests/unit/f7/*webgpu*test.ts && npm --prefix web run typecheck && npm --prefix web run build
```

A F9 reexecutou governança 473/428/33, Node181/181 e TSC em árvore isolada de conteúdo exato. Esbuild independente actor SHA256 `c97b4fdbfa83a6368338399d9cda8f631287593478b194ef07213f24ba5eff7b`, session `a7e35f257c603e2363aff0eea6b57c58ea88dc86eeec3673422d9f6161316a21`, source session `fc38e9af7611c7165742be37e333d52e62f4c9b6501c33342b4297eeb0d5d48b`. O build local do produtor parou por cargo ausente; não foi tratado como PASS. Build integral confirmado no push CI52321804819 do candidato exato, jobs F161818195681, E161818196279 e D161818196005, etapas de build completas. A literalidade é atendida pela combinação pre-build local independente e build CI exact.

CI A–G global não verde: A161818196041 falhou nos mesmos três erros mypy de `rust_bridge.py:1341/1368` já verificados em RVA03/RVB03 anterior; D161818196005/G161818196226 falharam no gate posterior ao build código2, logs brutos retidos e causas completas não determinadas pelo material sanitizado. Os três sintomas idênticos eram preexistentes (ex. run52302843091, run52300063666); estes quatro novos paths não os alteram. Não se promove release nem declara sucesso global.

## 5. Parecer F9

- Revisor independente: F9 (integração e QA).
- Commit SHA auditado: `76d714506443ec6e0835625544328e1f1d863de5`.
- Data (UTC): 2026-12-28.
- Parecer F9: accepted.
- Escopo: `private_Q01_B_RB_resident_actor_structural_math_ownership_build_only_no_native_training_quality_speed`.

Aceite estrutural/build apenas. RVB06 requer pré-registro fonte/roster exatos e única execução native software independente; não permite afirmar treino nativo correto, qualidade, desempenho, hardware ou Automático. C/D/E, GPI, EPI/MEPI, produto e stable permanecem intocados. Nenhum resultado privado do celular foi consultado/publicado.
