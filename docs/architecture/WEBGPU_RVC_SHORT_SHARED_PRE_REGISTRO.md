# RVC07 A3 — gate curto prospectivo C/RBC residente compartilhado

Gate F9 independente, **não executado**. Preserva integralmente os critérios científicos, casos e limiares do [pré-registro RVC07 A1/A2](../audits/FASE_13_WEBGPU_RVC_SHORT_PRE_REGISTRO.md). Ambos os resultados ND anteriores são preservados. Nenhum treino ou publicação é autorizado por este registro.

Base imutável `378772df1d353f0e74a0af7573d279fe187c241e`, árvore `5a32960446942a276af23230a8523cbfeccb28f3`. O gate de equivalência numérica corrigida (run 52780228065, artefato 18252239877, SHA256 ZIP `2f2b17cf6a5d86eb87bdd4dc18c5c3fd265c26cf0c88b7b65663920504f8bbc4`) foi auditado F9: 8 perfis, 74 linhas/fase; 13 oráculos adversários exatos. Nenhum aceite de treinamento decorre daquele resultado.

A base já contém a integração D4/D5. Este gate aditivo não publica a microcorreção do produto: a receita `candidate_overlay.py` do commit `c5c8ef612675ebf36d61ac2dc58b4cbd7eddb614` aplica **temporariamente** as duas guardas de finitude auditadas, +43 bytes cada, em checkout independente. Restaurar o checkout no término. O source manifest congela a base, os dois arquivos temporariamente corrigidos, o novo gate e os pins históricos. Reconstruir independentemente A2 (`83ca85309aa7f088e4e985a1f8e30fb4878303d7`, 357 pins), seus ancestrais, RB e o componente A2 sem editar arquivos históricos.

## Ciência preservada

Q01 anel acoplado sintético 6D/2u, caixa/alvo/custo unitário, RK4, sem GN. Exatamente 8 perfis, seeds 0/9, C/RBC, lean/audit, fonte u40, duas épocas ×24, 384 tentativas / 192 auditadas, H16, 1536/96 pontos. Exatas referências independentes raw64/represented64/ordered32, TOL64 atol1e-10/rtol1e-8, TOL32 atol1e-5/rtol1e-4, DS 1e-9; C detached e uma Adam combinada em ordem (R+B)+C. Critérios e comparador numérico idênticos A2. Três fault cases C lean seed0, mesmos protocolos de retenção, sem usar como positivos. Mesmo source, teacher, witness, trajetórias de fonte, cap96 MiB, spool audit 24 ×1.661.728 bytes.

## Traço alterado exclusivamente para arquitetura validada

C-only: 19/22 actor pipelines lean/audit, sem compilação de VI-score separada; RBC: também 19/22 pipelines, um único actor_shared_score e dois bind groups distintos, buffers de fase 0 e 1 de 4 bytes imutáveis, escritos uma única vez antes de compilar. Epoch RBC 24 dispatches fase 0 e 384 fase 1; C-only 0 e 384 C-score. Mesma ordem, 2113/2233 dispatches por época (+60 audit), mesmo número de Adam, mesmas cópias/maps/submits e tamanho dos pacotes. RBC +2 alocações/destruições, +8 bytes de upload inicial, 9 escritas em vez de 7, +48 bytes de reserva modelada; C-only invariantes de memória anteriores. Observer distingue bind IDs, pipeline real, ausência de fase alterada, fonte/teacher imutável, dados realmente lidos e limpeza. Nenhum fallback adicional.

Mesmo limite actor init 75s software, 30s run, 10800s browser, 1200s checker, job220min e lease/timeout históricos. Somente SwiftShader/Chromium software. Receipts sanitizados <=1 MiB; raw temporário removido. Não qualifica hardware, performance, política longa, Auto, produto, EPI/GPI/stable ou dados pessoais. Falhas científicas elegíveis changes_requested; referência inelegível ou falha não classificada ND, nenhum rerun automático.

Só executar após autorização explícita separada, GO remoto do SHA/árvore/manifesto e uma única execução. F9 independente auditará o receipt terminal antes de qualquer aceite.
