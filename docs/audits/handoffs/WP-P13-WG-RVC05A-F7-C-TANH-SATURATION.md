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

## Checklist produtor — Apêndice E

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
