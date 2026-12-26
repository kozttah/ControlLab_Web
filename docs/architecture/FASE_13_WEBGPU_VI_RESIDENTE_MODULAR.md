# Arquitetura experimental — VI FP32 residente modular (RVS00)

Em 26/12/2026, após RVI00 (três execuções negativas encerradas com BLOCKED_NEEDS_ARGON e parecer F9), o coordenador escolheu explicitamente experimentar kernels residentes menores. Referência do bloqueio: [RVI00](../audits/handoffs/WP-P13-WG-RVI00-F9-SOFTWARE-SMOKE.md) e [histórico RVI](FASE_13_WEBGPU_VI_RESIDENTE.md). Na última tentativa, não houve prova completa de execução software: o adaptador reportou perda do dispositivo ao construir o pipeline guloso da terceira fixture (VANT inicial), abaixo do prazo diagnóstico de 75 s, sem erros WGSL reportados; não é prova de erro numérico, gargalo físico ou causalidade da compilação. O protótipo modular muda a arquitetura de execução, não os critérios de ciência; por isso é um WP aditivo de diagnóstico separado, não a quarta tentativa do mesmo gate monolítico.

**Escopo** — F6 descreve contrato e oráculo independente, F7 prepara os kernels em scratch isolado, F9 mantém os testes independentes, fixa os pins e avalia o gate. Os consumidores/caminhos permitidos estão em PROJECT_STATE. Modelo 6D/2u, score/VJP/argmin e RK4 no FP32 experimental, sem GN, Adam, treinamento completo, MP18 ou extensão a outras ordens. Resultado intermediário não retorna à CPU; espera/controla apenas ciclo de vida e lê saída terminal. Passes menores, buffers persistentes (identidade e lifetime), redução com ordem lógica e desempate estrito da busca original; não publicar operação parcial. Registrar compile e init por fase, contadores e bytes modelados/exatos conforme disponibilidade. Um ganho de tempo não é condição nem alegação. Caso se revele inviável, preservar negativo sem novos loops além do limite AGENTS.

**Roster congelado** — quatro arquivos originais do RVI00:

| Fixture | SHA256 | Linhas / origens |
|---|---|---|
| wgsl-ring-initial.json | 860fa2402e44e389b1b5d9853247e0da8259e4acd5888dce0d750b9b1864b74e | 405 / 81 |
| wgsl-ring-descent.json | e84c3760cc8644bf22c0d921da4f7af84351d25d5a9d2f51abd2398a87cfb692 | 162 |
| wgsl-vant-initial.json | fc62745b784cda848d508fa77823e896d887b2a9e8fa2a7d1bc78fcfc2b0c3fd | 655 / 131 |
| wgsl-vant-descent.json | 73278733bac2abe7c2c2e52c9a208c6f9cae4dab54568644ce97c592fbdba37a | 150 |

Cópia byte a byte sob novo diretório, oráculo CPU independente e testes adversários F9. Pins de fonte/árvore, manifesto, workflow e scripts, layout, sequência e fórmulas de contadores reais e critérios de recursos serão congelados literalmente na nota prospectiva de F9 antes da execução, nunca deduzidos dos resultados. Preservar as tolerâncias do gate RVI00: flags e comandos exatos, erro máximo de score/endpoint/gradiente 1e−4, gradiente relativo p95 1e−4, regret local máximo 1e−4 e p95 1e−5, igualdade funcional da busca no shader (ação 2e−6, score 1e−6, gradiente 1e−4). Testar empate, não-finitude/recusas, cancelamento, loss e cleanup. Provar a sequência de dispatch do candidato e zero readback intermediário por greedy, com submit e map terminal únicos. Manter prazo normal 30 s, software explícito 75 s de init (cap original), 30 s run, timeout 300 s, job 20 min, browser e dependências pinadas RVI00 V3. Nenhuma alteração de fixtures/tolerâncias para passar. Não aproveitar RVI00 como prova positiva de browser.

**Gate literal**:

```sh
python scripts/project_governance.py && python scripts/check_python_format.py && (cd tests/performance/webgpu_resident_modular && sha256sum -c SOURCE_SHA256.txt && node static-test.mjs && python cpu-order-test.py && python cpu-adversary-test.py && RESIDENT_RECEIPT=/tmp/wg-rvs00-receipt.json timeout 300s python browser_gate.py)
```

A auditoria F9 é independente, sem skips, com recibo real sanitizado e bounded. Um diagnóstico isolado não equivale ao literal completo; EPI preexistente fora do baseline permanece bloqueador de formato global, sem mudar EPI ou baseline. Se não houver adaptador WebGPU software ou ocorrer timeout/loss/erro, resultado ND/negativo e nenhum aceite. Após 3 tentativas verificadas no máximo, bloquear conforme AGENTS §3.7. Se positivo, aceitação restrita ao gate funcional isolado, com novo parecer antes de qualquer continuação aditiva ou reconciliação prospectiva de dependências. Não altera RVI00, RVI01–06, MP18, MP17, outros aceites, Auto, stable, UI, produto/Worker, deploy, EPI ou GPU física.


## Candidato prospectivamente congelado RVS00, revisão F9

Manifesto de 12 arquivos `33327b6cdf978bd856ac0e8f6fc7c4f0f5d0dbcab11989db8da394950042c19f`; browser gate `800cb425f04bd4f73853965dcbca80529fae3fb9dd9ec2340bcb9d24e53daa85`; workflow manual `92b21638c5cb225f9cc293f387730af0abd5bb89a09443fe21e054441bb4e95e`; nota técnica prospectiva [ACCEPTANCE_PROSPECTIVE.md](../../tests/performance/webgpu_resident_modular/ACCEPTANCE_PROSPECTIVE.md) SHA256 `61d249e7bfb4f79e4c4b330503758b6a3947c5de8d234a000180ff3a1ac28ff4`. A F6 verificou a referência CPU e os adversários; F7 separou score, redução inicial, VJP selecionado, score de descida, redução final e VJP final. F9 revisou independentemente a equivalência das expressões escalares, buffers e quatro fixtures, os limites científicos originais e as negativas do gate. O protótipo usa três módulos, cinco pipelines e cinco buffers por perfil, sem leituras intermediárias da CPU por chamada gulosa. A arquitetura e contadores específicos estão na nota prospectiva; não copiar contadores da arquitetura bloqueada. Verificação local estática e CPU, sem prova de compilação/execução WebGPU real: o adaptador software local não foi reconhecido. A primeira execução CI isolada aprovada pela F9 ainda deve produzir evidência de execução; não constitui aceite ou publicação.
