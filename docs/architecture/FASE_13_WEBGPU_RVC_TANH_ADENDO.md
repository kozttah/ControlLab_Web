# Adendo prospectivo RVC05A — saturação do ator C e confirmação isolada D2

Coordenador autorizou "Corrigir e validar o caso isolado" após diagnóstico D1
aceito **somente** como diagnóstico. Evidência: [D1](../audits/FASE_13_WEBGPU_RVC_COMPONENT_D1_DIAGNOSTICO.md);
[A1](../audits/FASE_13_WEBGPU_RVC_COMPONENT_A1_ND.md) permanece ND; RVC05 PENDING.
Nada modifica seus critérios, fixture, ordem, comandos, dependências ou aceites históricos.

## WorkPackage corretivo prospectivo

Novo registro append-only `WP-P13-WG-RVC05A-F7-C-TANH-SATURATION`, F7,
dependente de RVC03 e RVC04 aceitos. Paths de F7 estritamente: dois seams
`web/worker/optimal_webgpu_actor_c_rollout.ts` e
`web/worker/optimal_webgpu_actor_c_term.ts`, novo helper
`web/worker/optimal_webgpu_actor_c_tanh.ts`, novo teste
`tests/unit/f7/webgpu_actor_c_tanh.test.ts`, e handoff
`docs/audits/handoffs/WP-P13-WG-RVC05A-F7-C-TANH-SATURATION.md`.
O Maestro acrescenta o registro PENDING, nunca altera os registros aceitos.
A F9 é proprietária dos novos paths `tests/performance/webgpu_rvc_component_native/correction/`,
`.github/workflows/wg-rvc-component-d2.yml`, deste adendo e de relatórios D2.
A F9 não modifica código de F7; valida origem, reversões, regressões e D2.
O parecer independente, com checklist Apêndice E e evidencia de D2 real,
é pré-condição de aceite de RVC05A. O aceite não fecha RVC05.

## Hipótese e limitação

D1 observou falha count_stop antes da primeira visita e, em sonda separada
na mesma sessão, WGSL tanh(-100) não finita. Evitar o built-in **apenas**
na região saturada finita de C. Em binary32, para |raw|>=10,
`1-tanh(10)=2/(exp(20)+1)<2^-25`; o arredondamento correto é o endpoint ±1,
a derivada representada `1-y*y=0`. Preservar signed zero, rejeitar NaN/Inf nos
guards existentes, built-in intacto no interior. Uma helper usada tanto no
rollout como na reavaliação do termo; sem eager select, sem hardsigmoid ou
modificação de custo, critic, VJP, estado visitado, física, flags,
denominador, snapshots, tolerâncias ou ABI. Não expandir o seam para R,
RB, R80, A5 ou EPI/MEPI. Reversão byte a byte de dois arquivos até os SHA
A1/D1 e de todos os shaders afetados; demais 308 pins D1 intactos.
A fonte nova e o teste integram o manifesto D2, sem reescrever os históricos.

## D2 — confirmação real exclusivamente de guard_h_+1

O ator saturante é exatamente o da fixture A1 (SHA e roster intactos).
Um único dispatch manual da workflow D2, única célula índice 9,
`guard_h_+1`, software SwiftShader Chromium 151.0.7922.34; os demais
14 casos **não** são executados na GPU. Os hashes dos 15 conjuntos de
shaders são gerados offline antes de native, revertidos para os hashes A1
exatos; o Worker original é derivado somente para impor índice 9 uma vez.
Não usar uma sonda substituta: executar os nove pipelines originais
(rollout, scan, init, 16 tiles de cinco passes, finish), comparar o raw
integral temporário com o comparador A1 sem qualquer edição, verificar
trajetória/stepping e IDs/flags/tails/ordem exatos, 16 visitas e Nvis,
score/gradiente/VJP do ator, norma, p/m/v/clock imutáveis, regra híbrida
DS 1e-9 e máscaras, referências raw64/represented64/ordered32 e stock.
TOL64/TOL32 intactas; a correção é rejeitada se qualquer critério falhar.
Observer A1: 84 dispatches, 17 buffers, 6 uploads, 8 D2D, um mapa,
um submit e cleanup real; nenhum raw, dados pessoais ou identificador de
GPU física no receipt agregado ≤64 KiB. Falhas fechadas e labels seguras.

Envelope prospectivo: abertura/mapeamento iguais A1, Worker 110 s,
browser comando 300 s, checker 120 s, job ≤25 min; sem retry automático.
Gate nativo D2 valida somente a correção no caso falho; nenhuma inferência
para A1/A2 completo, C/RBC composto, treino, hardware, desempenho, Auto,
produto ou stable. Uma repetição exigirá novo registro e autorização.
A1/D1, 273 pins históricos A5 e cadeia de reversões preservados. Se o
resultado D2 passar, F9 registra o parecer sobre RVC05A e só então Maestro
atualiza esse novo registro; o gate original RVC05 de 15 casos precisa de
nova autorização e pré-registro prospectivo com código corrigido, sem
alterar evidência/aceite anteriores.
