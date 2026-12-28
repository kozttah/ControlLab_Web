# Handoff independente F9 — WP-P13-WG-RVB03-F7-SCORE

Candidato remoto imutável `545338949394659141d6a87ae196b28872010dea`, árvore `78c5482b1c629ffe822c9db4af6f62a4e1e647ba`, base aceita `79af6f7124d4e11bd5c686c9b791371c9252c49d`. A F9 conferiu cada um dos nove blobs remotos, reconstruiu independentemente a árvore da base com esses blobs e obteve exatamente a árvore acima; não houve alteração do estado ou do código produtor no parecer.

## Checklist do Apêndice E

| Item | Critério | Aplicabilidade | Evidência independente F9 | Disposição |
|---:|---|---|---|---|
| 1 | API e contrato | Sim | Componente privado de ação arbitrária, Score24/guard100, uma passagem de 64 invocações, sem teacher search ou treino. | CONFORME |
| 2 | Diagnóstico/proveniência | Sim | q0/du0 origem terminal válida (depois de admissibilidade), q=dt/(1+dt)/du0 endpoint, q1/du0 inválido; comando físico testemunhado; status4 recusa explícita. | CONFORME |
| 3 | Testes analíticos/estruturais | Sim | 170/170 testes Node WebGPU independentes, oito novos; guards de ABI, cap−1, alias, loss/abort; testes não atestam execução WGSL. | CONFORME |
| 4 | Confronto independente | Sim estrutural | Comparação estática do prefixo stock e anchors: RK4/adjunto/cadeia harmônica/DS preservados, remove-se apenas scratch e roteamento greedy; substituição CPU não existe. Guard seletivo não é prova geral de precisão. | CONFORME |
| 5 | Ownership/independência | Sim | 9 paths F7 allowlisted, 7 deltas reconstruídos exatamente ao objeto Git anterior; nenhuma mudança nos manifestos aceitos. F9 sem escrita de código produtor. | CONFORME |
| 6 | CPython/Pyodide/Worker | Sim estrutural | Typecheck independente e build integral no CI imutável; sem GPU, treinamento ou comunicação Pyodide real neste gate. | CONFORME |
| 7 | Schema/migração | Não | Não há alteração de DTO público, migração ou seleção de motor. | N/A |
| 8 | Logs e resultados | Sim | Governança 473/426/33, Node170/170, typecheck, hashes de esbuild idênticos; código e árvore confirmados, build CI exato confirmado, ressalvas A/D/G abaixo. | CONFORME |
| 9 | Experimental | Sim | Reserva e lease emprestado, não medição de memória; nenhum claim hardware/speed, nem promoção pública. | CONFORME |
| 10 | Limitações/falhas | Sim | Uma pipeline e cinco bindings emprestados; zero allocation/copy/map/submit pelo componente. Seed0/9, one-shot RB; RVB04 deve provar numericamente score/du no Worker nativo de software. | CONFORME |

## Literal de aceite e CI

```sh
python scripts/project_governance.py && node --test tests/unit/f7/*webgpu*test.ts && npm --prefix web run typecheck && npm --prefix web run build
```

A F9 reexecutou os três primeiros passos sobre uma árvore isolada reconstruída a partir da base e os nove paths congelados: governança 473/426/33, 170/170 Node, TSC sem erros. Todos os sete spans reversos devolvem bytes exatos aos objetos Git da base, e os dois módulos públicos modificados têm apenas seams privadas aditivas. O build local literal do produtor parou pela ausência do executável cargo; não foi tratado como PASS. A compilação esbuild independente do módulo score produziu SHA256 `245c3c6bba451d289646366ae626b835ef8d1d887c4a204bb14611b91eb859ef`, exatamente igual ao produtor.

O passo `npm --prefix web run build` integral executou com sucesso no push CI **52302843091** para o candidato exato: jobs F (161753720274), E (161753719894) e D (161753720744) confirmam build de release completo, e C (161753720123) foi integralmente aprovado. Não se declara CI A–G verde: A (161753720353) falhou nos três erros mypy preexistentes em `rust_bridge.py:1341/1368`; D e G retornaram código 2 em gates posteriores ao build, com logs privados retidos. Na base imediatamente anterior, CI52300063666 já tinha exatamente os mesmos erros mypy (A161744493071) e D/G (161744493003/161744492973) código 2. Não há evidência de regressão introduzida por este delta F7; as causas completas dos D/G permanecem não determinadas pelos logs públicos sanitizados. A ressalva é mantida para as frentes responsáveis, sem promover release nem alterar aceites históricos. O escopo literal deste WP estrutural está cumprido por execução independente local e build remoto integral do mesmo conteúdo imutável.

## Verificação de contrato

O builder reutiliza o prefixo completo da WGSL seletiva até o roteamento greedy, com anchors únicos e binding scratch não usado removido. Mantém RK4 held, custo unitário harmônico, VJP físico e recuperação DS das máscaras. A origem terminal é tratada explicitamente após limites físicos; o endpoint e a inadmissibilidade seguem sentinelas stock. A incerteza status4 não é mascarada como sucesso. O gate atual não verifica a execução real nem os valores do cálculo WGSL.

A reserva do componente é explícita: input2052 B, output6144 B, guard25600 B, model4(K+366), physics8(K+46). Bindings esparsos 0/1/2/4/5, acesso somente leitura para input/model/physics. Os buffers são emprestados ao componente; encode usa uma passagem, sem upload ou readback próprios. Limites, cap e alias precedem compilação; o callback é limitado por seed e lifetime e compartilha tombstone R80/compose, mas tem identidade RB distinta. O acesso à física e fonte é protegido por capability symbol. Nenhum dado privado de dispositivos integra esta evidência.

## Identidades das fontes/testes

- `web/worker/optimal_webgpu_actor_vi_score.ts`: SHA256 `c7b8ae9f6ee532cff8429b2b220f59f8a9eb7d0d4218cdd16cd0e7a0a768f300`, blob `a445151f542831ea1bcc731e2a5bd47bff4e87ac`, 10478 B.
- `web/worker/optimal_webgpu_rvi_selective_train.ts`: SHA256 `fed4d1782ef8257d4a6a9beacb2636fa46b01909e2c16fa99e399656b77ca5a4`, blob `bf558a1d64c672d067d95de8c690f52d51e08a0c`, 44145 B.
- `tests/unit/f7/webgpu_actor_vi_score.test.ts`: SHA256 `66c5a7e110c28a947c2f2bf4ada19578153aafbc35f79984fbeed4510d95f516`, blob `e495aebd29bf394606f0d24b61ab05d1c5f4fff6`, 19435 B.
- `tests/unit/f7/webgpu_actor_r_session.test.ts`: SHA256 `4e01babfa4264110ca3e07e7fb4c2236a2104162f591b60fdd919ec966900d53`, blob `6d122de0be5e9c2b6a4e4ce6401ade29465168f2`, 44177 B.
- `tests/unit/f7/webgpu_actor_r80_session.test.ts`: SHA256 `5f0caa0cd06f45a49ada9e32fbec7d8484d7b75f1be4054c5280144a8c007e37`, blob `f8aa238610b361bd7e645ae36d635290a85af079`, 37992 B.
- `tests/unit/f7/webgpu_actor_r_fused.test.ts`: SHA256 `27889adf7aab5c7cc5626d976415588459e5c42622521f9eb75fa9bdf0a20d15`, blob `fa3d2a384e95e1f302f9019a9015c89bde03e14c`, 24720 B.
- `tests/unit/f7/webgpu_rvi_setup_wave.test.ts`: SHA256 `242fb67cf3f6c8f6ddc50e6c614d772ffec1dbed070b99aef94207c872a4ccbf`, blob `906a144d79393006b48ac0a56c044b2a42fd9a44`, 31893 B.
- `web/worker/optimal_webgpu_rvi_selective_train_session.ts`: SHA256 `8cdd42d9b8756733d220ba56dd5b5382eff426a13998c41748adc0d7eec248d8`, blob `661c43dab99b9b605d4d5439088858def3edda39`, 29128 B.
- `tests/unit/f7/webgpu_rvi_physical_session.test.ts`: SHA256 `4f4a489cf1e2cc713d82af811bf0c396a8454933e707d005b01fc6c7fb88cb7e`, blob `9da0f732059afcf2f823eca36c59ec5f129fe2e8`, 34105 B.



## 5. Parecer F9

- Revisor independente: F9 (integração e QA).
- Commit SHA auditado: `545338949394659141d6a87ae196b28872010dea`.
- Data (UTC): 2026-12-28.
- Parecer F9: accepted.
- Escopo: `private_actor_arbitrary_action_score_structural_contract_build_only_no_native_or_training`.

Aceite estritamente estrutural, não científico nativo. RVB04 ainda requer pré-registro congelado e uma execução independente software Worker, sem retry automático. Nada sobre hardware, ganho, qualidade de política, produto/Auto, C/D/E, GPI, EPI/MEPI ou stable é aceito por este parecer.
