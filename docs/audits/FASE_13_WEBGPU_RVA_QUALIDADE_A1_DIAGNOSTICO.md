# RVA07 — diagnóstico isolado A1: pin de empacotamento esbuild

A1 (7b9e96cabfd103baf5ccff79d731bf7e8b3a4069/tree ee1404b6f46e823e2d93a762245c4e23d876a358, manifesto bf9488477c6bae050bc6777595b1971f115e5aa066826b559984445fbaf5d37f) permanece ND, conforme registro FASE_13_WEBGPU_RVA_QUALIDADE_A1_ND.md. Não executamos novo browser, treino, piloto/heldout, nem política; diagnóstico somente estático. Autorização de investigação isolada não autoriza uma nova tentativa de qualidade.

## Incompatibilidade determinística reproduzida

Dois revisores F9 independentemente reproduziram o mesmo problema na verificação de embalagem anterior à execução do browser. O pin `session_bundle_sha256` do sidecar A1 corresponde à compilação de um overlay, no qual quatro arquivos importados são resolvidos para fora da raiz. O esbuild emite comentários de identificação do módulo relativos ao cwd. Em árvore completa de arquivos regulares, os comentários são diferentes, embora o código seja idêntico.

Mesmo comando do empacotador PH03, em cada raiz separada, esbuild 0.25.5 (package-lock exato), Node local v24.24.0, CI A1 Node 24.22.1:

```sh
web/node_modules/.bin/esbuild "$(pwd)/web/worker/optimal_webgpu_rvi_selective_train_session.ts" --bundle --format=esm --platform=browser --target=es2022 --legal-comments=none --outfile=/tmp/session.js
```

Local full source teve os 18 inputs de esbuild (metafile) e package-lock verificados independentemente por Git blob SHA remoto A1 (19/19). Artefatos gerados (não anexados):

| Build | Bytes | SHA256 |
|---|---:|---|
| overlay F7, antigo pin | 105525 | 6cc8b693f52e9be6121474c5973efb2cc0ccb513af09736825c364f92cc883e3 |
| árvore completa regular | 105477 | b1094045b02c2f2f4c3defbb3ce7fd8aa53a8e555bacd224ed78dcfffaee1847 |

Diff byte a byte contém exclusivamente quatro comentários de módulo `// ../rvt-root/web/bridge/protocol/{envelope,json,tensors,canonical}.ts` versus `// web/bridge/protocol/{envelope,json,tensors,canonical}.ts` (48 bytes de prefixos). Nenhuma diferença de instrução, matemática ou algoritmo.

Em `tests/performance/webgpu_rva_actor_compose/legacy_regression.py`, `physical_and_ring` chama `pack.build` e depois exige SHA256 do session.js igual a v["bundle"], **antes** de iniciar servidor/browser. R80 verifica este pin a partir do sidecar. A compilação regular reproduz incompatibilidade exata com esse guard `legacy_ph_session_bundle`; o pin antigo é incompatível com o checkout regular. Isso é uma causa estática demonstrada de falha no caminho obrigatório. O recibo A1 não continha o rótulo de exceção, portanto não alegamos que o runner tenha confirmado a linha nem excluímos um erro anterior.

## Proposta prospectiva de correção (somente carrier)

Se o coordenador aprovar, preservar o pin A1 no commit original e alterar unicamente o campo session_bundle_sha256 do sidecar vigente para b1094045... produzido da árvore regular. Não mudar os oito deltas inversos. Incluir no novo manifesto os 11 módulos de protocolo transitivos que não estavam pinados diretamente (todos já existentes, bytes A1). Fixar este diagnóstico no manifesto. Nenhuma mudança no fonte, shader, observer, algoritmo, teste científico, pré-registro, seeds, tolerâncias, hardware, Auto ou stable. O guard permanece igualdade SHA exata, não normalização permissiva de comentários.

Antes de qualquer nova execução validar o manifesto completo, reversões antigas, e repetir o comando esbuild em raiz regular com dependências pinadas, exigindo o novo SHA exato. Eventual verificação de regressão ancestral isolada deve ter recibo por estágio e condição fail-stop, sem R80, sem alterar prazo/contagens/históricos. Nova campanha R80 requer decisão separada. A1 segue ND e seus artefatos são preservados. Os aceites A/B/C, R2 e RVT permanecem inalterados.

Adendo de observabilidade A2: wrapper somente no harness F9, em volta da função old_regression original, grava stages históricos progressivamente (legacy_start, physical_and_ring, legacy_q01, complete_legacy, r2_lean, r2_audit, old_compare, complete) inclusive antes de apagar temporários. Falha relata exclusivamente a classe permitida e rótulo literal ValueError previamente extraído dos fontes pinados, nunca texto arbitrário, log privado, dados brutos ou novo resultado científico. O wrapper restaura os callables, não intercepta numerical output, não altera funções históricas nem ordem matemática. A causa acima dispensa reexecutar regressão isolada nativa apenas para diagnóstico; eventual novo gate completo A2 depende de autorização do coordenador. Sem mudar limites ou critérios.
