# Handoff produtor F7 — WP-P13-WG-RVC05A-F7-C-TANH-SATURATION

Base remota exata `6552f65484cf1f666ade457c6c86ff98838bfd62` (tree `65269494fb64666500419be27bcc29764b84c69a`). Escopo prospectivo solicitado pelo coordenador: corrigir e validar isoladamente a célula histórica `guard_h_+1` em RVC05, sem repetir a bateria. A revisão de ownership/adendo do Maestro é obrigatória antes da publicação desta correção dos dois caminhos C anteriormente aceitos. RVC03 e RVC04 preservam seus aceites históricos estruturais; RVC05 permanece PENDING. Não se declara novo aceite, native, treino, qualidade, hardware, velocidade, Auto ou publicação de produto. Sem dados móveis. Nenhuma mudança de R/RB/R80/A5, EPI/MEPI, GPI, D/E, stable, UI ou contratos.

## Causa observada e correção matemática

A evidência D1 independente em `docs/audits/FASE_13_WEBGPU_RVC_COMPONENT_D1_DIAGNOSTICO.md` demonstrou, em software Chromium/SwiftShader, falha de comando antes da primeira visita; sonda pós-mapa separada constatou que o built-in WGSL aplicado a raw -100 retorna não finito, e raw 0 retorna zero, no mesmo snapshot. Isso é consistente com a recusa estrutural observada, sem inferir a fórmula do compilador ou uma causa universal de GPU. Não é evidência de falha DS ou do comparador numérico.

O fragmento WGSL único `ACTOR_C_TANH_WGSL` é usado exclusivamente no rollout C e na reavaliação do comando C; aplica ramos explícitos, não select com avaliação ansiosa do built-in. Se raw não finito, devolve raw sem remover os guards originais de finitude. Se raw é zero (incluindo zero com sinal), devolve raw. Se raw finito >= 10 ou <= -10, devolve o endpoint representável correspondente. A tanh matemática satisfaz 1−tanh(10) = 2/(exp(20)+1) ≈ 4,1223e−9 < 2^-25, metade do intervalo imediatamente abaixo de 1 em binary32, e a distância decresce monotonamente. Portanto todo |raw|≥10 finito já arredonda exatamente a +1/-1 em binary32. No interior não nulo |raw|<10, o built-in original permanece. Não se muda função matemática, tolerância, limiar de admissibilidade ou mapeamento físico; o VJP usa sua derivada original 1−y² sobre a saída representada, que é exatamente zero na saturação. A seleção dos endpoints físicos garante que limites assimétricos sejam preservados bitwise; nenhuma alteração nas regras de reavaliação do comando e margem kink. Não se introduz CPU fallback, ramo novo de score/DS, buffer, trabalho de otimização, dispatch, treinamento ou mecanismo de comunicação.

## Ownership e preservação exata

Paths de código: `web/worker/optimal_webgpu_actor_c_rollout.ts`, `web/worker/optimal_webgpu_actor_c_term.ts` (duas seams corrigidas), `web/worker/optimal_webgpu_actor_c_tanh.ts` (novo fragmento privado), `tests/unit/f7/webgpu_actor_c_tanh.test.ts` (novo teste). Este handoff é a quinta adição/mudança; Maestro/F9 são responsáveis por adendo prospectivo, gate e revisão independente. Todos os 310 pins D1 permanecem bytewise, exceto os dois módulos C, restaurados exatamente por inversões ancoradas no teste novo. Os 299 pins A1 e 273 A5 mantêm-se verificáveis pela mesma cadeia. Nenhum pin existente, fixture, oráculo, roster ou tolerância foi alterado.

Seam rollout: remover a única importação dedicada, restaurar `const head=between(original,...)` sem chamada a replaceOnce, remover `${ACTOR_C_TANH_WGSL}` na concatenação types/finite/flow. Seam term: remover a única importação dedicada, restaurar `raw_y[k]=raw;y[k]=tanh(raw);` na substituição do head, remover `${ACTOR_C_TANH_WGSL}` antes de auditBase somente no forward. O teste de reversão rejeita ocorrência duplicada e comprova SHA256 integral original de cada módulo. Na derivação WGSL, apagar o único fragmento helper e restaurar a única chamada `y[k]=actor_c_tanh(raw);` a `y[k]=tanh(raw);` nos dois kernels modificados. A derivação **offline** com a fixture A1 intacta (SHA256 9d3b198f51c363dbc58e690796382cec25eb6c5896c9bc0435d510389edfc064) conferiu 135 shaders no roster histórico: 30 exatamente reversíveis, 105 idênticos sem alteração. Nenhuma execução de WGSL nesse teste.

## Evidência estrutural e regressões

Teste novo escrito primeiro: falhou inicialmente por módulo ausente. Depois da implementação, 3/3 testes dedicados em Node conferem forma explícita do branch, modelo JS f32 independente comparado ao valor matemático da tanh para ±0, ±9, vizinhos f32 imediatos de ±10, ±100, máximo f32 finito, recusa de NaN/±Inf pelos guards, derivada representada zero, mapeamento endpoint assimétrico e VJP, helper único nos dois kernels, nenhum uso nos kernels restantes, stock R original e verificação das duas reversões integrais de fonte. O modelo JS não é execução WGSL e não pretende reproduzir a função built-in no software; o gate real corrigido e independente é obrigatório.

Literal `python scripts/project_governance.py && node --test tests/unit/f7/*webgpu*test.ts && npm --prefix web run typecheck && npm --prefix web run build` exit0; governança 479/434/33, Node204/204 (3 novos, 201 históricos), TypeScript, wheel, Rust/WASM oficial 1.100.1 e 49 ativos verificados duas vezes. No ambiente local usou dependências lockadas previamente disponíveis; nenhum lock ou script modificado. Um ensaio anterior detectou incompatibilidade de tipos do caminho URL apenas no teste novo; corrigido com fileURLToPath conforme tipos do repositório e repetido o literal completo. Log final SHA256 c51bb4837dcdaba1df7538ed7193f4106974f3828afc914e45e0764549c19db9.

Hashes de arquivos finais:
- rollout 730ec6a3e940e85a4df86f6828c8ee1014b7732fbcdeed03fb1387c6ca20264a
- term 34eb882012f0e63cb87190444233469e290d5b8cb0ab24b6ecfbce1d1cfc0d1b
- helper 7cdeb799a96aa9a7598d57238c0792a2341280b61d4ba00ded93bfbbdd172884
- teste 48518a40e1172d0c15010da56360e7f8cb4cc96292d016fb8a5dcc1604862193

## Critérios do produtor — Apêndice E

1. API/ABI F1 privada e contratos C preservados; mesmos consumidores.
2. Guards nonfinite/flags/contagem, erros sticky e proveniência D1 preservados.
3. Teste escrito antes da correção e prova matemática da saturação binary32.
4. Modelo matemático independente offline e reversão dos pins; F9 native isolado ainda obrigatório.
5. Somente as duas seams e dois paths novos de código, além do handoff; adendo prospectivo e revisão F9 antes de publicar.
6. Node/TypeScript/build offline; nenhum claim Pyodide/native nesta entrega.
7. Sem schema público ou migração.
8. Literal, hashes, roster histórico e regressões documentados; sem benchmark.
9. Experimental privado, sem Auto ou promoção.
10. Nonfinite continua fail-closed; ausência de efeito sobre os restantes kernels, sem garantia extrapolada de outros dispositivos.

Solicita revisão independente F9. Após GO prospectivo, somente a célula original `guard_h_+1` deve executar uma vez, com comparator numérico original A1 (não apenas a sonda), 16 visitas esperadas e flags/guard/DS/VJP/máscaras/denominador/snapshot/cleanup comparados em critérios originais. D2 isolado não encerra RVC05 nem qualifica bateria15, treinamento, hardware ou performance.

## Parecer independente F9

Checkout detached remoto limpo do candidato `00309d3668ff649e997965ecf8f3a50ef9c9bd71`, tree `d0343fc8fb7432ee067464726bc988ced3da2282`, manifesto `fb89c9b9b944066e4836fbcc0c95d98f0101f00ade69e0d67eac4ba041c51ba4`; 325 pins, 310 D1 e 299 A1, 273 A5 e reversões históricas [18,8,10,11,7]. F9 confirmou duas seams de produtor exatamente reversíveis, 30 shaders revertidos aos bytes A1, outros 105 idênticos no roster histórico, fixture e comparador intocados, adendo/ownership prospectivos. Nenhum R/RB/R80/A5, produto, Auto, stable, EPI/MEPI ou GPI alterado. O texto de produtor foi preservado; somente seu cabeçalho de checklist foi renomeado para manter um checklist F9 único, conforme a governança.

F9 independently executou o literal estrutural (governança 480/434/33, formato 527 strict, 204/204 Node, typecheck, wheel/Rust WASM/49 ativos) e D2 offline 3/3; cutoff matemático conferido, valores de referência obtidos pelos oráculos anteriores, reversões e 14 adversários de receipt. A aprovação estrutural não pressupunha native.

D2 executado uma única vez, run GitHub Actions `52430179809`, job software `162187401153`, status SUCCESS; artifact `18107285944` ZIP 2.522 B SHA `af8ed1cb4bf5a9ef1c6bb7ea7ebc27afc8f3572b1d4192624d96b9deee19c6ab`; receipt 4.269 B SHA `fc8355391ed551b8fef53ec2176482acc5d875f1e56263292ac0086654ccf428`. F9 baixou artefato, conferiu digest oficial, source gates e checker literal offline contra checkout exato limpo, exit0; não repetiu execução nativa. As referências independentes raw64/represented64/ordered32 e local/stock, critérios DS, tolerâncias e flags/ordem originais permaneceram intactos. Confirmados 16 visitas, 16 comandos físicos [-1,0] e 16 reavaliações y/raw exatas, ctl0=1040 sticky0; 16 guardas DS, erro DS0, erro de estado0 nas três referências, erro máximo de gradiente 1,827667764310245e-12; p/m/v e clocks imutáveis; sem R/B ou Adam. Receipts sanitizados registaram nove pipelines, 84 dispatches, 17 buffers alocados e destruídos, seis writes 6212 B, oito D2D, um mapa 1789448 B, um submit, device destruído, zero erros; sem performance física ou treinamento. Detalhamento: [relatório F9 D2](../FASE_13_WEBGPU_RVC_COMPONENT_D2_CORRECAO.md). O raw integral foi comparado no runner, não publicado. Não é inferência de FD em ponto não suave, hardware ou generalização.

## Checklist F9 — Apêndice E

| Item | Evidência independente | Parecer |
|---:|---|---|
| 1 | Mesmo ABI F1 e consumidores C; D2 confirmou rollout e reavaliação sem alterar entradas/saídas. | Conforme |
| 2 | Flags, ordem, contagens, sticky0, hashes de fonte/runtime e receipt sanitizado; falha D1 preservada. | Conforme |
| 3 | Testes escritos antes, prova analítica cutoff corretamente arredondado em binary32 e VJP representado; 3 testes dedicados e regressões. | Conforme |
| 4 | A1 comparator independente intacto, referências raw64/represented64/ordered32/stock e local same-snapshot, DS exato, D2 native real: 16 visitas, 16 guardas, erro DS0. | Conforme |
| 5 | Ownership prospectivo, somente duas seams reversíveis e helper/teste/handoff; 325 pins, nenhum fixture, expected ou tolerância reescritos; 30 shaders reversíveis, 105 idênticos. | Conforme |
| 6 | CPU/oráculos e Dedicated Worker Chromium/SwiftShader neste único caso, Node/typecheck/build e WASM ativos; nenhuma alegação Pyodide/produto. | Conforme ao escopo |
| 7 | Nenhum schema público, migração ou nova API de usuário. | N/A |
| 8 | Literal estrutural 204/204 Node, 3/3 D2 offline, job SUCCESS, ZIP/receipt digests; benchmark hardware não é deste WP. | Conforme |
| 9 | Experimental C privado, no produto/Auto/hardware/performance, RVC05 segue PENDING. | Conforme |
| 10 | NaN/Inf permanecem fail-closed, sticky/flags/cancel/cleanup preservados; D1 negativo e A1 ND mantidos, bateria A2 pendente de autorização específica. | Conforme |

## Resultado e escopo

- Revisor independente: F9.
- Commit SHA auditado: `00309d3668ff649e997965ecf8f3a50ef9c9bd71`.
- Data (UTC): 2026-12-29.
- Parecer F9: accepted.
- Escopo: `private_c_only_tanh_f32_saturation_d2_single_guard_h_plus_1_software_no_rvc05_acceptance_training_hardware`.
- O aceite se aplica exclusivamente a WP-P13-WG-RVC05A-F7-C-TANH-SATURATION. Não encerra RVC05, não aceita A1 nem A2; não qualifica integração, treinamento, hardware, qualidade ou desempenho. Preservar aceites anteriores e histórico, nenhum novo teste automático.
