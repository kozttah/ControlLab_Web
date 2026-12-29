# RVC05 A1 — parecer diagnóstico independente F9 (ND)

**Data UTC:** 2026-12-29. **WP:** WP-P13-WG-RVC05-F9-C-COMPONENT-NATIVE. **Parecer F9:** blocked_by_gate (ND para a campanha componente; changes_requested para capacidade diagnóstica do auditor). Não é aceite parcial do WP nem refutação demonstrada do algoritmo. RVC01–04, RVB06 A5 e todos os históricos permanecem aceitos. RVC05 continua PENDING; nenhuma mudança de critérios, produto, UI, Auto, EPI/MEPI, GPI, D/E, stable, qualidade longa ou hardware.

## Identidade e execução única

- Candidate commit `e740a93263c6777d6bcc93c10e3486ec3e2d8b15`, tree `dfef7a4f71c2f87bafbee75ca4fd6ff5ca37af6c`, manifest `3a01c4f860a0c99827bf3bafc813503adbaee35f2de11438ba1bfaa97688e962`.
- F9 independente confirmou antes/depois em checkout remoto detached limpo `source_gate.verify(environment=True)`: 299 hashes, 273 históricos A5 exatamente preservados, cadeia reversões [18,8,10,11,7], deps aceitas e WP PENDING. O receipt contém a mesma identidade, fixture `9d3b198f51c363dbc58e690796382cec25eb6c5896c9bc0435d510389edfc064`, seis bundles exatos e Chromium151.0.7922.34.
- Run GitHub `52412447282`, job software `162127581490`, attempt1, terminal failure. Log sanitizado confirma `RVC05 stage literal-browser failed; private log withheld` e exit1; upload de artifact sucesso. Nenhuma segunda execução.
- Artifact `18099493852` ZIP 5129 B, SHA256 `851ff124de10fd9288a18ff893318be1cb7f4e31ce3af9a1f9d74455cfd63fbd` igual ao digest servidor. Apenas receipt.json (28227 B, SHA256 `a58accf89201b5f947289fb514e6297cc555273668000913dee8f4c8e2051245`) e status.json (59 B, SHA256 `a7b79833ca6a1cff75901100e364123d4dffa1a3a35d85758d95491bb51b0c16`). Status literal-browser, returncode1, success=false; receipt stage=native, failure_label=readback_invalid, success=false, hardware=false, training=false, qualified=false.
- O checker integral exato recusou o receipt A1 (`receipt_keys`, porque é esquema de falha, não receipt completo). F9 conferiu individualmente os nove records anteriores contra roster/pins, `verify_native`, stock CPU e hashes; nenhum raw de execução está no artifact. As métricas científicas registradas são resultados do comparador no gate e não recomputação de arrays nativos ausentes pós-run. Não se declarou passagem dos demais casos.

## Nove records completos preservados

| Caso | Visitas | Guardas resolvidas | Erro máx estado raw64 | Erro máx gradiente local |
|---|---:|---:|---:|---:|
| empty_C (recusa esperada) | 0 | 0 | 0 | 0 |
| empty_RBC (recusa esperada) | 0 | 0 | 0 | 0 |
| mixed | 15 | 0 | 1.1281214534e-6 | 1.7464499625e-8 |
| zero_moments | 1 | 0 | 2.3841857932e-9 | 0 |
| tail62 | 498 | 2 | 9.6242108473e-6 | 2.4272375141e-9 |
| tail63 | 513 | 2 | 9.6242108473e-6 | 2.7890805698e-9 |
| max1024 | 1024 | 0 | 3.2947305649e-6 | 1.0518853227e-7 |
| asymmetric_RBC | 75 | 0 | 2.0482534226e-6 | 9.5877639786e-9 |
| asymmetric_flip_RBC | 75 | 0 | 2.0482534226e-6 | 9.5877639786e-9 |

Total 2201/2297 visitas previstas; 9/15 records (7 positivos e duas recusas C vazia esperadas), 4 guardas DS naturais dos tails, maior erro DS 4.7739590059e-15; máximo estado raw64 9.6242108473e-6, gradiente local 1.0518853227e-7. O par assimétrico recebeu scores realmente invertidos (SHA do upload de origens distinto, demais cinco uploads idênticos) e readback integral idêntico, SHA `13319cab59d856e457dc12132b086dba341a64de48f12620189a4f3cbf65adfb`; evidência nativa C não hinge. Stock independente TOL64 e ambos FD foram conferidos de novo no host; sem GPU R/B ou Adam. Foram verificadas 11 recusas tipadas prospectivas nos três primeiros casos.

Observer dos nove records: 756 dispatches (18 rollout/scan +738 C); 54 writes, 73208 B; 72 cópias, 9 mapas, 9 submits, 16105032 B mapeados; 153 buffers alocados e 153 destruídos, 9 dispositivos destruídos, 12 encoders (três descartados nos faults), 0 erros uncaptured nos records. Maior reserva modelada 24161384 B, não memória real. A célula falha e as posteriores não recebem crédito nesses contadores. Sem timing de GPU física, sem treino, sem p/m/v publicado. Não há qualquer dado de celular ou de dispositivo do coordenador.

## Isolamento concreto: leitura estrutural do rollout

Primeira célula não concluída na ordem prospectiva é `guard_h_+1` (índice9), início dos seis canários DS históricos. A etiqueta `readback_invalid` vem do Worker que captura `RVIError.reason===invalid_readback`. Para índice9 não há adversários/faults intencionais; a única chamada alcançável com esse reason é `validateActorCRolloutReadback(vis,ctl,rows)` de RVC03, após asserções de mapas/chronology nativos e antes de registrar o resultado do perfil, antes do comparador científico Python. A normalização de ctl65..67 para essa chamada é cópia diagnóstica especificada, não mudança do buffer original. Não é uma falha demonstrada de score/VJP ou da magnitude DS.

O erro do validator é genérico para toda a conjunção: shape, códigos count/stop, IDs/flags, tail/padding, finitude/margens, sentinel inválido, continuidade ou total. O **raw packet da célula falha não foi retido**; não há como determinar qual desses checks disparou, nem se pr4 estava sticky, nem provar cleanup final por observer da célula incompleta. O log privado foi deliberadamente retido pelo workflow. Não concluir causa física/numérica específica de um reason genérico.

Verificação offline independente da própria fixture K5: x=[.5,.5,.5,0,0,0], ação p produz raw=[−100,0], comando matemático=[−1,0], f=[0,0,0,u0+1,u1,0]=0 e saída x igual em todo H16. Raw64, represented64 e ordered32 dão 16 visitas, stop horizon=4, ctl[0]=1040, ctl[64]=16, margens domínio .5/alvo .19999999 e kink ator 0. Em Node, packet analítico manual com esses bits (não resultado GPU) passou o validator: 16 visitas, 1 horizon, 0 outros stops. Sete contraprovas isoladas (ctl0 ausente, total incorreto, tail não canônico, flags, continuidade, ação NaN e margem negativa) produziram todas o mesmo reason invalid_readback. Logo o fixture/oráculo não demonstram incompatibilidade estrutural e a etiqueta sozinha é insuficiente.

**Hipótese, não diagnóstico comprovado do driver:** canários DS são os primeiros com preativação saturante −100 (anteriores p em intervalo pequeno). Tanh matemática e NumPy dão −1 exatamente. Implementação ingênua via exp(2 abs(raw)) em FP32 estoura para infinito (exp200), quociente inf/inf retorna NaN; erro de aproximação fora do intervalo também é possível. O shader já recusa comando não finito/fora dos limites e pode deixar ctl0 sem stop/total, provocando structural refusal. Não há evidência de que SwiftShader usou essa fórmula, nem de que esse foi o conjunct real. Não alterar saturação, física, tolerâncias ou fixture com base nessa hipótese.

## Próximo passo recomendado, não autorizado neste parecer

Preservar A1, todos os bytes/roster/tolerâncias do gate principal e o resultado ND. Pré-registrar e obter autorização específica para **uma única célula diagnóstica guard_h_+1**, usando exatamente a mesma fixture/snapshot/WGSL e buffers (sem treino, sem demais14 perfis). Somente no auditor/observer, após mapa final, conservar evidência sanitizada bounded: nome/código de fase, pr4 sticky (enum fechado), primeiro count/stop/total e número de slots não vazios, primeiro conjunct de validação por categorias fechadas, flags/finite/margens e hashes. Se comando não finito/fora de faixa, medir separadamente um witness isolado de tanh(−100) em mesmo software apenas com autorização e sem substituir fixture/alterar produto. Sem raw arrays no artifact, sem texto livre de erro, no retry do roster. Reproduzir com mesma versão/runtime quando possível; se software local distinto declarar limite. Se confirmar erro de kernel, F7 corrige em WP/adendo prospectivo sob ownership e F9 preserva históricos; se o problema for auditor, corrigir somente auditor e regressões. Novo gate completo A2 somente com critério/identidade pré-fixados após diagnóstico e autorização específica. Sem mudança retrospectiva de A1.
