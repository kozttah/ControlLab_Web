# Handoff produtor F7 — WP-P13-WG-RVC04-F7-C-TERM

Base remota exata `f10905ab16929164d19ea242fb1efa6cffea9327`, árvore `5b14278e71b3a9c18f01cf671a486c8f872ef9e8`, detached. RVC03, RVB04 e RVC02 aceitos. Somente três paths novos autorizados; sem alteração histórica, produto, Auto, stable, EPI/MEPI, GPI, D/E, UI ou schema; sem native, treinamento, hardware, desempenho, qualidade, CI ou dados móveis.

## Componente matemático

`optimal_webgpu_actor_c_term.ts` recebe as visitas destacadas do rollout RVC03 e recursos já residentes do inventário RVC02. Não calcula distribuição, não consulta teacher, não usa B hinge, não propaga gradiente pelos estados passados, não usa D/BPTT. Normaliza cada visita física para o ator, repete o forward da mesma rede p congelada e confere ação física e margem kink bitwise com o rollout. As expressões MLP forward/reverse são extraídas por âncoras únicas da implementação aceita. A avaliação score/VJP físico vem da mesma fonte arbitária seletiva RVB03/RVB04/A5, preservada por reversão exata: apenas novo entry, status sticky e verificação de admissão tile (incluindo count zero explícito) são inseridos. Critic e física hi/lo são os buffers emprestados originais, sem recarga e sem reconstrução de parâmetros. As máscaras, flags, guard statuses, comandos e margens de score são verificadas; divergência entre flags reais score e rollout recusa, não altera distribuição. Score inválido=1/du=0, terminal endpoint du=0, e origem-alvo é recusada se aparecer no conjunto destacado. Incerteza DS status4 válida gera pr[51]++/erro128, sem fallback. O módulo não altera `network` p/m/v ou clock, não aplica Adam, não combina R/B/C e não aceita epoch.

Para cada visita, VJP paramétrico do ator com cotangente física `du * action_half_range / Nvis`, seguido da derivada tanh e ReLU estrita original. Nvis é a contagem residente integral calculada por RVC03, não o tamanho do tile. Mantém cada parâmetro acumulado entre chunks, adicionando cada gradiente de visita em ordem canônica (não soma subtotais). O custo C é a soma das pontuações na mesma ordem dividida por Nvis. Perda independente de labels e do sinal q−q_teacher. Nvis=0 marca erro sticky256 antes de quaisquer scores/VJPs/Adam. O chamador descarta epoch incompleta em qualquer falha; raw scratch parcial não se torna policy.

## Roster e ABI

- `createActorCTerm(device, resources, opts)` compila sete pipelines, bound once, com recursos emprestados; `encode(encoder)` grava 82 passes, nenhum submit, upload, map, copy, alocação ou destroy de buffer/device. Cancel/loss/timeout/lease fecham referências; chamador não deve submeter encoder incompleto e é único dono do device.
- Init: 6 WG64; valida progress e ctl, zeroa acumulador C para distribuição não vazia.
- 16 tiles fixos: cada um forward 1 WG64, score 1 WG64, VJP 1 WG64, acumular 6 WG64, contadores 1 WG1. Rank denso nativo encontra estado por prefix count/stop de cada origem RVC03, sem segunda lista compactada. Tile vazio escreve score count0, score compara ao count residente e retorna antes de guard/matemática; VJP/reduce no-op; stats só incrementa ordinal. Guard stale de tile anterior nunca entra em tile vazio. Score também recusa count0 forjado em tile não vazio ou ctl inconsistente. Sem host no laço.
- Finish: 1 WG1; verifica contagem integral/16 tiles/ordem, escreve gC no segmento3P de reduced4P (preserva os demais), C loss/norm ponderados por n/A e últimos C em pr[40..43], counts/min/max/last visits em [44..47], contadores score em [48..51], stops em [52..55], actor min_margin/near_kinks em [10..11]. `ctl[64]` Nvis, [65] ordinal 16, [66] soma de q FP32 por bits, [67] processed=Nvis. pr[4] sticky em falha; pr[38] modo3/4; pr[10] inicial f32=1e30. Para canário isolado rows1..64, iniciar pr[0]=rows,[1]=[4]=[5]=0; nenhum Adam/clock aqui.
- Uso de buffers (4 B alinhados, inteiro sem offsets variáveis): progress224B, rolloutControl272, rollout86016, network4056, rowGB86528 (cache56 por visita, sobrescrito por grad338 após forward; reutilizar só após R/B terminar), rowStats3072, cAccumulator1352, reduced5408, scoreInput2052, scoreOut6144, guardMeta25600, model4*(K+366), physics8*(K+46), audit opcional1661728. K1..256 canário, K90 Q01; rows1..64 canário ou1534/1535. Sem rowGR extra, nenhuma nova alocação; ≤7 storage bindings lean e 8 audit. Score bindings0 input,1 model,2 scoreOut,3 progress,4 física,5 guard,6 rolloutControl. F1 cap combinado e vida útil permanecem exigidos no RVC06; margem modelada256488 B não é RSS nem memória real.
- Audit: 2 minibatches/bloco, 207716 words por batch; bloco GPU1661728 B. Cada visita escreve na posição `(batch%2)*207716+64*168+rank*189`, 21 words raw rollout seguidos de168 words score/VJP: ordinal0, y1..2, raw y3..4, masks5..6, margin7, kink count8, q9, zero10..13, h/k preactivations14..41, score42..65, guard66..165, zero166..167. Zero padding e bloco/ACK/spool são obrigação RVC06; componente não mapeia, não aloca e não guarda host arrays. Audit e lean mesmos corpos matemáticos, witness writes exclusivos em audit. F9 compara trajetórias independentes e score/VJP same-snapshot, gC/norm, flags/contagens/branch e atual alocação/transferência; contadores/mock sozinhos não provam ciência.

## Evidência estrutural/offline

Literal `python scripts/project_governance.py && node --test tests/unit/f7/*webgpu*test.ts && npm --prefix web run typecheck && npm --prefix web run build`: PASS, exit0, governança 479/433/33, Node201/201 (6 novos +195 regressões), TypeScript PASS, build completo wheel/Rust WASM/bundles, 49 ativos verificados duas vezes. Usou Node24.24.0, Python3.12.16 e toolchain oficial Rust1.100.1/wasm32 + ativos lockados SHA256, recuperados no RVC03, sem edição de script/lock/estado.

Testes novos: reversão exact score derivation; fonte matemática/denominador/ordem/default zero; roster81+1 passes e audit layout; capacitação tail1/62/63/64 e1534/1535, cap−1/alias/binding/limites; mock prova ausência de upload/alloc/copy/map/submit/destroy e recusa timeout/loss/cancel/lease entre passes. Não são execução de WGSL nem oráculos numéricos.

- código SHA256 `edb17dc5243a2626018e2eae1a745ff48df1f4f4a3e057439d4e1fd55fdf9c3c`, blob `3a42c43bf6c32ffa13aa40b93e0aac990f493aec`
- teste SHA256 `f753aeec6fdb2e76c87df3a005f5448d14ea87f29e1fb4abd55dbcdd5362051b`, blob `29f095c1dbdf8637ac16565deb99929d0946152d`
- log literal SHA256 `3070a5ed546b0882d852406f634599cece1edd80a8cfc84216c7cb8ac20c45f5`
- manifesto build local SHA256 `e1bf9bb78b958b9518cf6d7e111ac5333b63705393e630c524d5d6bbbee40cac`, WASM `ec2914498bd64a9754c388ac2ccd409863dcd4b0fbd3327654667676351cc5d8`. Bundle produto não importa componente experimental, manifesto não muda; build não é publicação.

## Critérios de handoff — Apêndice E (produtor)

1. API/ABI F1 e RVC03 fixados, handoff consumidor RVC06/F9.
2. Erros, status, flags, masks, contagem, invariantes e buffers emprestados explícitos.
3. Testes estruturais prévios à otimização, nenhum claim de desempenho.
4. F6 independente e F9 native futuro obrigatório (RVC05).
5. Somente os três allowed paths novos, histórico preservado.
6. Node/TypeScript/build offline; nenhum claim Pyodide/WebGPU real.
7. Sem schema público ou migração.
8. Literal e hashes acima; nenhum benchmark.
9. Experimental privado explícito, sem Auto.
10. Fail closed para cap, zero visita, guard/flags, count, lease/cancel/loss; inspeção nativa, auditoria completa e epoch transacional dependem de RVC05/06/07.

Solicita revisão F9 independente. Nenhum aceite, native, treinamento, hardware, velocidade ou qualidade alegado.


## Parecer independente F9

Checkout detached independente da base exata `f10905ab16929164d19ea242fb1efa6cffea9327`, árvore `5b14278e71b3a9c18f01cf671a486c8f872ef9e8`. Patch produtor SHA256 `1dcfa9356d9dd54d4c0f32546a5ed98122e97402632ac33047b6b53687fc2b7a`. Código blob `3a42c43bf6c32ffa13aa40b93e0aac990f493aec`, SHA256 `edb17dc5243a2626018e2eae1a745ff48df1f4f4a3e057439d4e1fd55fdf9c3c`; teste blob `29f095c1dbdf8637ac16565deb99929d0946152d`, SHA256 `f753aeec6fdb2e76c87df3a005f5448d14ea87f29e1fb4abd55dbcdd5362051b`; handoff produtor blob `85536c129111490ff1c28be070d046bc87f6b18b`, SHA256 `9a0dd5a9af406fcfd32f078fa29e0a4a565f640e56cd7d99b320c915ae175536`. Sem alteração de código/teste pela F9; preservado conteúdo do produtor, renomeado apenas cabeçalho de critérios para checklist único. Todos os 273 SHA256 de fonte A5 coincidem.

Literal independente completo `python scripts/project_governance.py && node --test tests/unit/f7/*webgpu*test.ts && npm --prefix web run typecheck && npm --prefix web run build`, exit0; governance479/433/33, Node201/201 (195 históricos +6), TypeScript, wheel e Rust/WASM oficial1.100.1 e bundles, integridade de49 ativos duas vezes. Não é execução WGSL; não há benchmark ou resultado físico.

A F9 inspecionou as duas substituições ancoradas do score arbitrário e a reversão exata: preservados corpo seletivo, helpers DS e física original, exceto admissão do tile, sticky e entry privado. Comparação do corpo MLP forward/VJP com stock e referência F6: normalização das visitas físicas, reavaliação snapshot e ação/kink bitwise, cotangente física multiplicada por half-range e dividida pelo Nvis integral antes de tanh/ReLU, sem hinge, teacher, trajetória diferenciada ou atualização p/m/v. Gradientes inválidos e terminal endpoint zerados pelo score; status4 e divergência de flags recusam, sem reset de erro. A proteção de ramo/DS não substitui a comparação independente dos valores e magnitudes com o oráculo híbrido que usa x32/u32 reais e física raw, conforme A5. Não há progressão de Adam/clock, nenhuma combinação de R/B/C neste componente.

Microteste independente offline do mapeamento inteiro prefix-rank (sem executar shader): 1.012 distribuições em n=1,62,63,64, casos todos zero, todos16, alternados e 250 vetores pseudoaleatórios por tamanho, 383.532 visitas; a sequência das 16 fatias coincide exatamente com o produto origin-major/time da enumeração independente, sem duplicatas/omissões e processed==total, incluindo cauda vazia. A inspeção do shader confirma que o acumulador por parâmetro parte do total anterior e soma cada visita em ordem (não subtotais), e a perda soma cada q antes da divisão única por Nvis. Init zero recusa por sticky256; tiles vazios admissão count0 antes de score/guard, VJP/redução no-op, stats somente incrementa ordinal. Finish escreve apenas segmento 3P de reduced e pr10/11,40..55 compatíveis F1, com norm e mean ponderada pela quantidade de origens, não pelo número de visitas. Os testes futuros devem verificar resultado real dos branches, inclusive incerteza, e protocolo de abortar epoch parcial; não há inferência científica por contadores isolados.

ABI confirmada F1: sete pipelines, 1+16×5+1=82 dispatches por minibatch; isolamento dos passes, ≤7/8 bindings lean/audit, zero bytes novos (todos os papéis emprestados), score input2052 B, output6144, guard25600, rowGB86528, rowStats3072, reduzido5408, C1352. Audit 2×207716×4=1661728 B, rank1023 termina antes do header, nenhum buffer extra e nenhum mapa/upload/submit/copy/alocação no componente. R/B só podem reutilizar buffers sequencialmente após sua redução; clear de padding, lifetime, fonte/lease, cap integral 96MiB e spool binário com ACK e descarte são obrigações do compositor. Cancel/loss/timeout/close e cap−1/refusações testados em mocks; nenhum dispositivo físico, execução nativa, treinamento ou dado móvel. As fronteiras de numeric parity, audit witness e contadores reais continuam gate RVC05/RVC07, não afirmação deste aceite.

## Checklist F9 — Apêndice E

| Item | Evidência independente | Parecer |
|---:|---|---|
| 1 | API privada e ABI F1/RVC03; entradas/saídas, roster e handoff consumidores. | Conforme |
| 2 | Conteúdo dos buffers emprestados, cotangente, guards, status, contadores e limites documentados. | Conforme |
| 3 | VJP stock, perda C detached, redução ordenada, Nvis integral e tile zero; testes estruturais. | Conforme |
| 4 | Reversão exata e inspeção F6/A5 independentes; microteste inteiro de 383532 visitas; gate numérico real futuro. | Conforme ao escopo |
| 5 | Somente três adições autorizadas e 273/273 pins preservados. | Conforme |
| 6 | Node/TypeScript/build offline; sem execução nativa. | Conforme ao escopo |
| 7 | Sem schema público ou migração. | N/A |
| 8 | Governança, 201/201 Node, typecheck, build/49 ativos exit0. | Conforme |
| 9 | Zero novo buffer, sete pipelines/82 passes/8 bindings máximos; sem medição de performance/heap/hardware. | Conforme ao escopo |
| 10 | Zero visitas/flags/guard sticky, cap−1, alias, limites, timeout/loss/lease/cancel; próximo gate independente bloqueador. | Conforme ao escopo |

## Resultado e escopo

- Revisor independente: F9.
- Data (UTC): 2026-12-28.
- Parecer F9: accepted.
- Escopo: `private_q01_C_RBC_detached_score_VJP_ordered_actual_visit_denominator_structural_only_no_native_hardware_speed_quality`.

Identidade auditada: base e blobs acima. Maestro publica o candidato PENDING, confirma SHA remoto, usa assessed_commit na transição e registra orçamento uma única vez. RVC05 gate nativo isolado, RVC06 compositor, RVC07 validação curta continuam PENDING. Nenhuma alteração de produto/UI/Auto/EPI/MEPI/GPI/stable/D/E, dado móvel, treino, qualidade longa ou desempenho.
