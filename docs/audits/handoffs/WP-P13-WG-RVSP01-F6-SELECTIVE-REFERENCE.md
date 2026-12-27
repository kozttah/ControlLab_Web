# Parecer independente F9 — WP-P13-WG-RVSP01-F6-SELECTIVE-REFERENCE

## Checklist de handoff (Apêndice E — CL-DIR-001)

| Item | Critério | Aplicabilidade | Evidência | Veredito |
|---|---|---|---|---|
| 1 | API e contrato revisados | Sim | Referência privada CPU, checkpoints compatíveis, modos base/A/B distintos; guard apenas no VJP inicial selecionado não terminal. | CONFORME |
| 2 | Status, diagnóstico e proveniência | Sim | Comparadores primário físico FP64 e secundário representado FP64, contadores e máscaras, recusas tipadas; não constitui autenticação do DTO. | CONFORME |
| 3 | Testes analíticos prévios | Sim | Prereg congelado; h/k ambos sinais e zero, VJP de controle observado, tie/ULP, terminal, no-valid, overflow e stale. | CONFORME |
| 4 | Confronto independente | Sim | CPU referência RVI01 original e modelo separado em FP64; F9 literal 24/24 e 30 fronteiras em três braços. | CONFORME |
| 5 | Ownership e expected values | Sim | Dois arquivos F6 novos, sem alteração de RVI01, checkpoints originais e limites prévios; comparador independente da candidata. | CONFORME |
| 6 | CPython/Pyodide | N/A Pyodide neste WP CPU | CPython/NumPy executados; GPU, WASM e Worker não reivindicados. | N/A |
| 7 | Versão e migração de schema | Sim, nenhuma migração pública | Escopo privado CPython; sem rota, UI, Auto ou escolha pública. | CONFORME |
| 8 | Evidências e resultados | Sim | Base/A/B 30/30 cada, máximos e p95 abaixo dos limites prospectivos; métricas, identidade e literal abaixo. | CONFORME |
| 9 | Classificação experimental | Sim | Seleção prospectiva A, oracle físico CPU apenas; sem certificação universal, velocidade ou qualidade GPU. | CONFORME |
| 10 | Limitações e falhas registradas | Sim | A2 histórica preservada, falsos negativos naturais zero vacuamente, terceiro retry não utilizado; P02/P03/P04 exigem gate independente. | CONFORME |

## 5. Revisão independente

- Revisor independente: F9 — integração e QA científica, não implementadora F6.
- Commit SHA auditado: 2da0fafcf0fa3824f3fb0c38bb454924a7c28b10
- Tree auditada: 72f67c9625a8e378676f29223129bfa54c78af04
- Base: 2284f1a95c0116c4a3e45153a4507d9267eedb50; Q01 previamente aceito, RVI04/04A bloqueados.
- Data (UTC): 2026-12-27
- Veredito F9: accepted
- Escopo: referência CPU de precisão seletiva e escolha do modo A de acordo com prereg; não aceita implementação GPU, RVI04, treinamento GPU, u40, ator, desempenho físico, Auto ou produto. Não usa o aceite Q01 para promover uma rota GPU.

## Identidade e literal

Candidato somente dois caminhos novos; nenhum arquivo científico/teste antigo modificado. Fonte `control_lab/optimization/optimal_control/webgpu_rvi_selective_precision.py`, blob 2c137d8cabbd617d1756fc1333f02f9a04678195, SHA256 7caee7b985e5d4ef1de45c531e179e6768219acf01f18617f65b8cbd5a99f9be; teste `tests/unit/f6/test_webgpu_rvi_selective_precision.py`, blob 674def2db4198ca00274440795f83edf44ef0d22, SHA256 41cfe343db87975d9fabae83b67561dfa6877378f04846c9a88b06e2ff983421. F9 conferiu ambos blobs locais e SHA256, FETCH_HEAD e tree. Estado idêntico ao candidato; F9 não alterou o checkout. Nenhum teste pulado.

Literal:
```sh
python scripts/project_governance.py && python scripts/check_python_format.py && python -m pytest -q tests/unit/f6/test_webgpu_rvi_selective_precision.py tests/unit/f6/test_webgpu_rvi_reference.py
```
Resultado F9 rc 0, governança 391/436/33, formatação 422 strict e 1.982 blocos legados/141 arquivos, pytest 24 passed em 32,54 s, literal 33,357 s; stdout+stderr 125.145 B SHA256 5a95827d3fc6037fc8e98cf63024e69fd42402fdf49773e81a5ce06813202bc9. CPython com venv e OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1; acomodação ambiente somente leitura PYTHONDONTWRITEBYTECODE=1, RUFF_NO_CACHE=true, PYTEST_ADDOPTS="-p no:cacheprovider -s", sem trocar comando, teste, amostra, critério ou método. O tempo é do gate CPU e não benchmark. F6 preflight anterior V2/V4 e testemunhos de força causal não substituem o literal final V2/V5.

## Contrato e roster prospectivos

Ring e VANT congelados RVI01, seeds 0/9/17 cada, N=1536 V=96, duas atualizações de VI e cinco fronteiras por célula (treino/val antes das atualizações 1 e 2, treino final). Total 30 fronteiras, 28.800 estados de origem por braço e 60 grupos de estágio; mesma política de sementes, pesos congelados, estados, ações e geometria. Primário FP64 físico original (constantes/dt/geometria/normalização raw) com parâmetros FP32 exatos promovidos, não pesos de treinamento GPU ou FP64 diferente; secundário FP64 representado arredondado a partir de FP32. O teste rejeita stale oracle (mesmo arredondamento físico/IR e peso promovido exatamente); autenticidade e reserva privativas são escopo P02.

Base reproduz bit a bit RVI01 FP32 (ações, scores, gradientes, máscaras, winners, traces e count). A guarda fixa min|h/k inicial|≤1e-4 do incumbente selecionado admissível não terminal; A substitui somente máscara ReLU no VJP inicial FP32 pelo sinal do oráculo físico FP64, não score, direção projetada, conjunto de etapas/candidatos ou comparação estrita; B recalcula o VJP inicial raw64 e converte du uma vez a FP32 para mesma projeção; candidatos e desempate originais. ReLU matematicamente zero usa derivada zero. Terminal/no-valid bypass; overflow no VJP selecionado recusa explicitamente.

Critérios congelados: score/endpoint/grad/rel95/arrependimento de estágio ≤1e-4, p95 regret ≤1e-5; mesmos limites para arrependimento final vs FP32 legado e raw64; zero falso negativo de sinal no roster; máscaras/admissibilidade exatas; gradiente exclui somente margens perto dos kink/fronteiras (não exclui arrependimento). FP64 representado secundário também registrado, não substitui primário. A preferencial se passar, B apenas se A falhar e B passar; não se ajustou limiar nem tolerância posterior aos resultados.

## Resultados F9 30/30 por braço

| Perfil | Fronteiras | Origens | Initial valid | Terminal inicial | No initial | Guard | Nonterminal | Avaliações de candidatos por braço |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| ring 0/9/17 | 15 | 14400 | 14400 | 4767 | 0 | 85 | 9633 | 100899 |
| VANT 0/9/17 | 15 | 14400 | 7549 | 2325 | 6851 | 46 | 5224 | 87672 |
| total | 30 | 28800 | 21949 | 7092 | 6851 | 131 | 14857 | 188571 |

Os três modos tiveram exatamente os mesmos contadores e 30/30 PASS; 131/14857=0,88174% guard não terminal (ring 85/9633; VANT 46/5224). Zero h_diff/k_diff, sign_disagreement, false_negative e zero_scale nos grupos naturais em todos os braços. Isto é evidência vacuamente favorável de ausência de falso negativo nos snapshots CPU, **não** prova ter corrigido divergência natural de GPU. Contagem anterior de 261 incluía terminais e não é taxa formal. 139.698 candidatos admissíveis, 42.379 exclusões de suavidade para as métricas de gradiente (97.319 restantes), exatamente iguais entre braços e comparadores.

| Máximo por fronteira/grupo | Raw físico FP64, base/A/B | Representado FP64, base/A/B | Limite |
|---|---:|---:|---:|
| Score | 1.4493667388482123e-7 | 1.445710066105832e-7 | 1e-4 |
| Endpoint | 3.746468753007548e-7 | 2.930879572371481e-7 | 1e-4 |
| Gradiente | 8.644278573499697e-8 | 8.241971827249728e-8 | 1e-4 |
| Gradiente relativo p95 | 3.010059391750238e-7 | 2.7643592038215096e-7 | 1e-4 |
| Regret local max | 7.752204500555138e-8 | 7.752203856625783e-8 | 1e-4 |
| Regret local p95 | 0 | 0 | 1e-5 |

| Braço | Comandos mudados ring/VANT | Final regret vs FP32 max/p95 | Final regret raw64 max/p95 | Final regret representado max/p95 |
|---|---:|---|---|---|
| base | 0/0 | 0/0 | 8.175015187017465e-8 / 6.339814784261932e-10 | 8.175014010181059e-8 / 5.078915066292211e-10 |
| A | 0/0 | 0/0 | 8.175015187017465e-8 / 6.339814784261932e-10 | 8.175014010181059e-8 / 5.078915066292211e-10 |
| B | 52/19 | 5.960464477539063e-8 / 0 | 8.175015187017465e-8 / 6.339814784261932e-10 | 8.175014010181059e-8 / 4.932482200459276e-10 |

Máximos/p95 são os maiores por fronteira; não representam percentil de um pool agregado de amostras. Ring/A raw64 final max 8.175015187017465e-8, p95 5.072754438728566e-10; VANT/A raw64 max 6.250990547407298e-8, p95 6.339814784261932e-10. Todos os critérios e 30/30 fronteiras passam, selecionado A conforme prereg. B também passa, com 71 comandos diferentes. Não há redução do trabalho numérico nem demonstração de aceleração ou superioridade de A em qualidade de política final. Os testes RVI01 originais repetiram também o confronto FP64 produção/FP32 e os testes fixos, sem alterações.

## Testemunhos construtivos não vacuamente corretivos

Testes V5 executados em h e k, cada um com sinais positivo/negativo/zero: cancelamento analítico FP32 h/k=0 versus raw64 +2^-25, FP32 +2^-24 versus raw64 -2^-25, zero exato em ambos. A máscara seletiva restaura o gradiente analítico, score forward idêntico. Para cada um dos seis casos, dinâmica controlada xdot_0=u0, u0=0, mantém endpoint e cancelamento; VJP de controle errado zero é restaurado a não zero no primeiro, errado não zero é restaurado a zero no segundo, zero correto preservado no terceiro; du corrigido coincide com raw64 atol1e-15/rtol1e-4. Ties nominais, no valid, máscara incorreta, terminal, ULP adjacente ao zero, overflow e stale recusados/tratados como definido. Sem montagem dinâmica do código científico ou ajuste de fixture após resultado. Esses seis casos são testemunhos CPU, ainda não de GPU real.

VANT seed0, atualização2, row1141, incumbente inicial [-1,0] e h7 próximo do kink. Perturbação apenas da máscara inicial h7 reproduz score errado 0.520315408706665 do testemunho A2; tanto A como B recuperam score 0.5193885564804077 exatamente com direção/projeção original. CPU referência já não possui sinal natural errado nessa linha; é testemunho de causalidade local, não reconstrução de pesos GPU reais apagados conforme privacidade. A2 regret histórico 0.0009268628675416224 > 1e-4 continua falha; A1/A2 e handoffs negativos não são reclassificados.

## Disposição

P01 aceito somente como referência experimental CPU e seleção A. P02 pode implementar descriptor/reserva privativos conforme prereg congelado, mantendo P03/P04 dependências e verificação nativa separada. P03 deve provar aritmética seletiva e tratar sinal incerto como recusa; P04 deve observar em Worker real não só guard ou dot isolado, mas divergência de sinal inicial real do original FP32 corrigida de forma observável no VJP/direção, ambos os lados e camadas, com roster, candidatos, tolerâncias e testemunhos prospectivos; ausência de testemunho é ND, não vitória. No comportamento empírico não há certificado universal de sinal, erro ou estabilidade. Não autoriza A3 do gate RVI04, treino u40 GPU, RVI05/06, ator, Auto, hardware, produto, desempenho, ou integração de produção. Q01 fornece referência CPU não trivial; mesmo com P04 futuro positivo, decisão explícita do coordenador é necessária para nova campanha de integração/treino e qualidade. Stable/EPI/MEPI intactos.
