# Handoff produtor F1 — WP-P13-WG-RVC02-F1-C-SESSION

Base main e5b4a77abf923f9556189d2d911c852890f9da1b, árvore c1ee6ef459a0b1dd25849446ccf688c8041bb770; dependências RVC01/RVB06 aceitas. Candidato privado, sujeito a revisão F9 e confirmação de viabilidade F7. Sem edição histórica, governança, produto, Auto, EPI/MEPI, GPI, stable, D/E; sem native, hardware, treino ou dados móveis.

## Contrato
Lease e tombstone compartilhado com composição anterior, sem reuso nem abertura concorrente. Perfis Q01 seeds0/9 u40/960, ativos 1534/1535, B64, H16, duas épocas/48 tentativas, C-only/RBC pesos unitários absolutos. Proof e seals da própria fonte, teacher compactado não substituído; identidade do DTO derivado F6, actor p/m/v e ordem original. Python entrega somente p/m/v inicial (4056 B), ordem de cada época e metadados; nenhuma realimentação de teacher, gradiente ou CPU. A garantia do mesmo device/handles requer implementação F7 e prova nativa F9, token não atesta hardware.

Pack LE 7×338 FP32 p/m/v, último combinado/R/B/C, 56 palavras de progresso tipadas: 40–43 C média/norma e last; 44–47 total/min/max/last visits; 48–51 invalid/terminal/guard resolved/unresolved; 52–55 stops alvo inicial/invalid/terminal/H16. Parser verifica contadores, gradientes, ordem R+B+C e estados de erro; não calcula rollout, score, VJP ou Adam. C divide por visitas reais de cada minibatch, métricas de época ponderadas por n/A. Zero visitas recusa; combinado zero preserva estado. Audit digest por cada um dos 12 blocos em ordem por época, nunca substitui inspeção das testemunhas reais. Última época staged até selo pós ator e fonte viva/íntegra; falha/cancelamento/loss preservam checkpoint anterior.

## Modelo de reserva
Fonte residente inteira 71.437.752 B; handoff 2.504.456/2.504.696 B inclusive staging/host. Inventário nominal ator seed0 audit:
- teacher: 55,224 B
- permutation: 6,136 B
- network: 4,056 B
- rowGR: 86,528 B
- rowGB: 86,528 B
- rowStats: 3,072 B
- reduced: 5,408 B
- cAccumulator: 1,352 B
- rollout: 86,016 B
- rolloutControl: 272 B
- progress: 224 B
- corrections: 192 B
- pack: 9,688 B
- packMap: 9,688 B
- scoreInput: 2,052 B
- scoreOut: 6,144 B
- guardMeta: 25,600 B
- audit: 1,661,728 B
- auditMap: 1,661,728 B
Pack: 9688

Registros 4B alinhados e offsets de palavras; binding inteiro sem offsets variáveis. Rollout 1024×21 palavras: x6, successor6, action2, origin/step/stop/flags4, domínio/alvo/kink margins3. Padding explícito, contagem residente; C por chunks64 em ordem origin-major. C reutiliza scratch de R/B após redução concluída e retida em reduced; sem sobrepor fases em voo, preservando fonte, teacher, p/m/v, path e acumulador C. C finaliza antes do único Adam. Rollout forward sem crítico, score/VJP independentes em C. Nenhuma alocação extra de teacher. Qualquer scratch/layout/lifetime não modelada recusa e requer revisão prospectiva.

Auditoria usa uma única dupla audit/auditMap, exatamente dois minibatches completos por bloco: 64 origens RBC ×168 palavras, 1024 visitas ×189 (21 rollout +168 score/VJP), 48+10P palavras batch (metadados, pre/post p/m/v e 4 gradientes). Padding explícito; sem reduzir dados ou alterar o bloco. Cada bloco 1.661.728 B; spool máximo 24×1.661.728 =39.881.472 B no disco, nunca manter testemunha bruta em RAM após ACK antes próximo bloco; sem feedback matemático. Modelo dois device + quatro host copies +2MiB objetos/transientes; adicional 2MiB de histórico pequeno, descritores/alinhamentos/metadados.

|seed|lean B|audit B|
|---|---:|---:|
|0|80.465.592|100.406.328|
|9|80.466.072|100.406.808|

Teto 100.663.296 B, margem mínima modelada 256.488 B. Cap−1/0 recusados antes de alocar nova sessão. Limites de buffer/binding, workgroups, invocations, width e 8 storage bindings e condições integrais da fonte. Não mede RSS/PSS, driver ou memória física. Implementação deve demonstrar inventário compatível, falhar com recursos não modelados.

## Critérios Apêndice E (produtor, não parecer F9)
1. API versionada, contrato/fixtures estruturais e handoff consumidor F7.
2. Status, erros, seals, hashes, histórico limitado e checkpoint retido.
3. Testes cap/shape/contadores/zero visitas/clock antes de kernel.
4. Oráculo independente F6 aceito; F9 revisará adversários e native separadamente.
5. Ownership: somente dois novos arquivos F1 e handoff, histórico intacto.
6. CPython somente; Pyodide/Worker real posterior.
7. Sem schema público/migração.
8. Literal completo e logs locais; sem benchmark.
9. Experimental explícito, sem promoção.
10. Fail closed em cap/lease/fonte/visitas/guard/status; inventário prospectivo deve ser confirmado F7/F9; sem ganhos ou qualidade alegados.

## Revisão V2
F9 identificou que V1 aceitava contagem positiva com todas as origens no alvo. V2 exige visitas totais no intervalo [origens não terminais + (H−1)×origens encerradas por horizonte, H×origens não terminais], além dos limites originais por minibatch. Uma origem terminal contribui zero; cada origem que alcança H contribui exatamente H; as demais não terminais contribuem no mínimo uma. Regressões via commit vivo recusam todas terminais, mistura parcial acima do limite e erro de uma visita acima/abaixo, preservando o checkpoint válido anterior. Mistura parcial exatamente no limite é controle positivo.

F7 confirmou a viabilidade **modelada** por slots fixos origin*16+step, sem segunda cópia compactada. Os 64 words de controle codificam contagem/stop e quatro words globais total/chunk offset/loss/status; contadores no progresso. Prefix rank residente localiza a visita; 16 chunks fixos de 64, chunks vazios no-op explícito; Nvis=0 recusa o minibatch inteiro antes de Adam/commit. Cada VJP divide pela contagem nativa completa e o acumulador C soma cada visita na ordem, não subtotais por chunk. Rollout/score flags permanecem distintos e divergência de ramo não resolvida recusa. Zerar padding por compute strided in-place, sem buffer/upload extra. Spool somente binário em disco, um bloco a cada ACK; liberar referências/map/espelhos antes do próximo bloco, sem manter arrays brutos, base64/JSON ou época inteira em RAM; nenhum callback ou readback por minibatch, nenhuma realimentação da CPU. Inventário físico/driver e contadores nativos ainda não verificados.

V2 também exige a compatibilidade de mínimo/máximo atingidos e do tamanho da cauda com o total de visitas. Teste adicional recusa máximo impossível com total isoladamente válido. Literal produtor V2: governance 431/479/33, formatação 510 estritos e 1982 blocos legados/141 arquivos, Ruff limpo, pytest 322/322 (34 novos +288 regressões, 21,79s).

## Revisão V3
F9 demonstrou que os limites V2 separadamente não garantiam extremos e cauda simultâneos: mínimo1, máximo100, tail50, total123 em 24 batches. V3 fixa o tail, reserva uma posição full para cada extremo distinto ainda não realizado pelo tail, e limita a soma das posições livres no intervalo inteiro [min,max]. Para o exemplo, 21 livres, fixed151, total admissível [172,2251]. Também trata tail igual ao min/max ou ambos; capacidade do tail e demais limites origin/horizon permanecem. Testes commit vivo com checkpoint prévio recusam 123/171/2252 e aceitam fronteiras172/2251; tail=min/max/ambos tem positivos e negativos. Não implica reconstrução do roster a partir de contadores agregados: auditoria real F9 permanece obrigatória e nenhuma mudança de cap ou matemática.


## Parecer independente F9 — V3

Candidato V3 na base remota exata `e5b4a77abf923f9556189d2d911c852890f9da1b`, árvore `c1ee6ef459a0b1dd25849446ccf688c8041bb770`; F9 em checkout detached independente. Código blob `9a72c756f1d1f2e28dda9e9d15b2c1413a1fb840`, SHA256 `969ba9ea7213e957a468cd191ffc207541c49ab5425ebf93382cb745d55efb0d`; teste blob `e3f6db33cd9767d7f00c85dbbb0839983032a9cf`, SHA256 `9888926493d037d4dd0ebb090db3f7c2eb0aa33249eaa23373423fa7b1e340cb`; handoff original F1 V3 SHA256 `40848490b0efd2737986eee741652f610a575c355657aeb9a8cc3c063f4bcdf4`, conteúdo preservado (apenas título e nível de checklist adequados à governança). A F9 não modificou o código/fixture/teste do produtor. Todos 273 hashes fonte A5 intactos; somente os três paths permitidos são novos.

## Checklist F9 — Apêndice E

| Item | Evidência independente | Parecer |
|---:|---|---|
| 1 | Capability privada C/RBC, DTO e schedule F6, source u40 próprio; sem contrato/rota pública. | Conforme |
| 2 | Identidade, selos, profiles seed0/9, token/owner, order e pack, hashes, zero visitas, staging e cancel/loss. | Conforme |
| 3 | Parser de contadores corrigido para origem alvo e extremos/tail simultâneos; contraprovas anteriores agora recusadas. | Conforme |
| 4 | F9 testou independentemente commits vivos impossíveis e limites positivos, com retenção exata da epoch1; sem usar mock como prova nativa. | Conforme |
| 5 | Apenas três adições autorizadas, F9 independente, 273/273 pins anteriores preservados. | Conforme |
| 6 | CPython estrutural, literal e regressões completas; Worker nativo futuro, não afirma hardware. | Conforme ao escopo |
| 7 | Sem DTO público/migração. | N/A |
| 8 | 333/333 testes CPU, governança, formato e Ruff passaram, sem execução de treino. | Conforme |
| 9 | Reserva modelada 96 MiB; slots e spool condicionais à realização F7 e auditoria nativa F9; sem medição física. | Conforme ao escopo |
| 10 | Cap−1/0 recusados antes de source/tombstone/alocação, falhas retêm epoch1, zero visita recusa, branch/cleanup e source proof. | Conforme |

## Contraprovas e verificação independente

V1 aceitava um pacote com todas as origens no alvo (Nvis logicamente zero) e visitas positivas/Adam; V2 impôs limite superior H×origens não terminal, mas não combinava simultaneamente extremos atingidos, soma e última cauda. V3 fixa o tail, reserva uma posição distinta para cada extremo não atingido no tail e limita exatamente a soma das posições livres. F9 verificou a função `_visit_extrema_feasible` via enumeração exaustiva independente de B=2..6 e contagens1..4 (todos combos de min/max/last/total coincidiram com existência de distribuição). Sem alegar reconstrução do roster a partir de agregados, ainda obrigatório o teste native independente.

Com source estrutural próprio, seed0 C e seed9 RBC, epoch1 válida, segundo ticket/ordem e pacote sintético, F9 comprovou: (a) todos 1534 alvos com 24544 visitas e nãozero updates recusado; (b) min1,max100,last50,total123 recusado; (c) mesma tríade total2252 recusada; (d) fronteiras172 e2251 aceitas, com epoch2 **não** autoritativa antes de post-seal e promovida após selo original; (e) tail63 com 1009 visitas recusado. Em todas as recusas, export após commit permaneceu exatamente igual ao checkpoint epoch1. Testes de cap−1 nas quatro combinações seed0/9 × C/RBC audit com `_profile` instrumentado para falhar se acessado comprovaram recusa antes de acesso à fonte, tombstone e criação de sessão; opening limpo. Literal independente 333 testes (288 históricos +45 novos), 479/431/33 governança, formato510 estrito/1982 blocos legados/141 arquivos, Ruff PASS. Sem treinamento ou dados móveis.

## Reserva e condição F7/F9 prospectiva

Modelo máximo seed9 audit 100406808 B de 100663296 B, margem 256488 B (seed0 100406328, margem256968); actor GPU 3711636/3711676 e host 16943696/16943856, audit block 1661728 B, spool 39881472 B no disco, reserva histórica 2097152 B. Inventário por papel, alinhamento4B e caps individuais conferidos. A F7 revisou a viabilidade modelada: slots fixos, rank residente/16 chunks/no-op explícito, redução C em ordem de visita, ≤8 bindings por split pass, reuso R/B só depois de redução, audit dois batches, clear strided e spool binário autenticado com ACK/liberação antes do próximo bloco, sem JSON/base64 de raw arrays ou retenção de época em RAM. Não é prova de peak físico nem da futura realização; qualquer papel extra, falha de limite/vida útil/ACK ou necessidade de CPU por batch bloqueia a etapa estrutural/nativa posterior e requer adendo, não redução de H16/evidência/tolerância. O gate nativo deve verificar todos os recursos, source/teacher real, branches, gradients/Adam e visitação independente, sem inferir correção por contadores apenas. V3 corrige exclusivamente aspectos estruturais do parser e testes.

## Resultado e escopo do aceite

- Revisor independente: F9.
- Data (UTC): 2026-12-28.
- Parecer F9: accepted.
- Escopo: `private_q01_C_RBC_immutable_session_contract_modeled_96MiB_two_batch_audit_atomic_cpu_structural_only_no_native_hardware_speed_quality`.

Identidade científica auditada: base e blobs exatos acima. O Maestro deve publicar o candidato PENDING, conferir o SHA remoto, usar seu `assessed_commit` na transição e registrar o orçamento uma vez. RVC03 rollout, RVC04 termo C, componentes/gate native e composição continuam PENDING; não há aceite implícito, nem alteração de produto, Auto, stable, EPI/MEPI, GPI, D/E, política ou qualidade física.
