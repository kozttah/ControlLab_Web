# Handoff independente — WP-P13-WG-RVB01-F6-RB-ORACLE

## Identidade do candidato e escopo

Commit auditado `0a6d67479180cf75e1d9076bce08c2e2449c212a`; árvore `b17e46671bc2dbd57225b5c1b0ffc99f2bdfc56b`, sobre o planejamento prospectivo `ab64933268b2c7136f3dcd98a6d2e8b125ec4ee2`. F9 conferiu independentemente o commit remoto e os blobs dos dois únicos arquivos acrescentados, bem como o estado e documento de planejamento inalterados (`946dbae5c33f52a535d7b6ebad1520e94dfd4156`, `889a019418ed2560b477b9407fa5cfcfecf80dbf`). A reconstrução local independente da árvore, a partir da base exata `3cba90f7851c71af7c1c6e6357e35e46fc5e0165`, reproduziu exatamente `b17e46671bc2dbd57225b5c1b0ffc99f2bdfc56b`. Os arquivos históricos de matemática, testes, manifests e demais caminhos permaneceram imutáveis.

| Arquivo | Bytes | SHA256 | Git blob |
|---|---:|---|---|
| `control_lab/optimization/optimal_control/webgpu_rva_rb_reference.py` | 8643 | `cafa2113644a14a5734286087a05877783299dad04245eceafc56ec0f08381fa` | `b927893f6a0e5362a7129305d91e74b7ac5faa41` |
| `tests/unit/f6/test_webgpu_rva_rb_reference.py` | 15376 | `5ecbe9386144d2bac8c9a26f86c28d247557400880e212f3c6281948a0748662` | `d97fefd90c8db4763242d1c6f37f7801ee12c8d6` |

## Checklist do Apêndice E

| Item | Critério | Aplicabilidade | Evidência independente F9 | Disposição |
|---:|---|---|---|---|
| 1 | API e contrato | Sim | Helper privado para perfis B-only e R+B, derivação Q01 seeds 0/9 pretrain2 e zero refinamento, pesos absolutos unitários habilitados, inputs tipados; nenhum RPC ou alteração de DTO público. | CONFORME |
| 2 | Diagnóstico e proveniência | Sim | Revisão de `hold_scores`, `rb_batch` e `rb_snapshot_oracles`: scores e derivados físicos, máscaras, gap/hinge, perdas/gradientes por termo e único passo Adam. Guarda dtype/shape/finitude e geometria raw→representada. Caller deve selar teacher, critic, ordem e membership; não há substituição de teacher. | CONFORME |
| 3 | Testes analíticos | Sim | Hinge estrito em igualdade e nextafter, origem alvo, endpoint alvo, inválidos, limites inclusivos/nextafter, diferenças finitas longe de branches, duas escalas de atuador assimétricas, kinks e preservação do estado Adam com gradiente exatamente zero. | CONFORME |
| 4 | Confronto independente | Sim | 40 comparações adicionais com stock escalar/batched em B/R+B, cinco tamanhos 1/2/62/63/64, Q01 e bounds sintéticos assimétricos, terminal/fora; discrepância máxima no gradiente combinado 1,11e-16. Seis comparações adicionais de Adam stock com snapshot f32 promovido a f64, momentos não triviais, clocks 0/15/47, parâmetros/momentos/variâncias/clock conformes. | CONFORME |
| 5 | Ownership e independência | Sim | Dois blobs F6 permitidos; hashes e árvore reproduzidos. Helper usa referências analíticas RVI/RVA anteriormente aceitas, não chama stock `one_step_terms`. Fixtures e tolerâncias anteriores intactas. F9 executou revisão e testes independentes; sem modificação do código produtor. | CONFORME |
| 6 | CPython/Pyodide/Worker | Sim, CPython apenas | Literal completo CPython passou no overlay exato, sem execução Pyodide/Worker/GPU. Este aceite não extrapola runtime; prova nativa independente pertence aos gates seguintes. | CONFORME |
| 7 | Schema/migração | Não | Não introduz alteração de schema público, migração, configuração de motor ou rota de produto. | N/A |
| 8 | Logs e resultados | Sim | Literal F9 governance 473 WPs/424 aceitos/33 corretivos; format 1982 blocos legados em 141 arquivos e 491 check Ruff estrito; pytest 53/53 em 39,16 s (19 novos e 34 históricos). Hashes completos no quadro acima. | CONFORME |
| 9 | Experimental | Sim | Perfil científico privado, restrito; nenhuma execução GPU, treino completo, desempenho físico, qualidade fechada, promoção Auto ou alteração de defaults. | CONFORME |
| 10 | Limitações e falhas | Sim | Canário construtivo expõe divergência de branch em kink raw/representado, não a oculta nem aplica zona morta. Guarda seletiva, testemunho nativo, identidade da sessão, lease, cap/footprint e gates de treino ficam explicitamente separados. | CONFORME |

## Conclusão científica

A perda de regressão R preserva a média quadrática por elemento na ação normalizada. B preserva a média por linha de `max(q_actor-q_teacher,0)`, com derivada ativada somente quando o gap é estritamente positivo. O gradiente físico usa a semiamplitude correta antes do VJP do ator. Origem terminal válida retorna q=0 e du=0; chegada terminal no endpoint com custo unitário retorna q=dt/(1+dt) e du=0; linhas inválidas q=1/du=0 permanecem no denominador. R e B são combinadas em ordem R depois B, sem normalização de pesos, com Adam aplicado uma única vez sobre o gradiente total e skip exato quando zero, preservando p/m/v/clock.

O oráculo analítico usa a mesma fotografia: geometria original raw64, geometria e constantes representadas promovidas a 64 bits, ordenação explícita FP32. Teacher, critic e parâmetros do ator são congelados; nenhuma busca nova de teacher ou treino paralelo. Os confrontos stock independentes mantiveram as tolerâncias herdadas FP64 atol=1e-10/rtol=1e-8; os testes do oráculo comparam o modelo representado a 64 bits com FP32 ordenado usando atol=1e-5/rtol=1e-4; as diferenças finitas usam tolerância de truncamento e ramos estáveis. O contraexemplo de representação junto ao kink fica explícito; não há qualificação global das decisões discretas.

## Verificação literal independente

```sh
python scripts/project_governance.py && python scripts/check_python_format.py && python -m pytest -q tests/unit/f6/test_webgpu_rva_rb_reference.py tests/unit/f6/test_webgpu_rva_r80_reference.py tests/unit/f6/test_webgpu_rva_reference.py
```

Resultado F9: 53/53 em 39,16 s, 19 novos e 34 históricos. O candidato remoto e o overlay exato avaliado têm os mesmos blobs e a mesma árvore reconstruída. As amostras adicionais F9 foram geradas por RNG determinístico independente e confrontadas com o código stock, não por resultados escolhidos pelo candidato. O caso assimétrico é somente um canário sintético, não um novo perfil de produto. Os resultados de treinamento ou medições em dispositivos não integram esta entrega.

## 5. Parecer F9

- Revisor independente: F9 (integração e QA).
- Commit SHA auditado: `0a6d67479180cf75e1d9076bce08c2e2449c212a`.
- Data (UTC): 2026-12-28.
- Parecer F9: accepted.
- Escopo: `private_Q01_RB_independent_oracle_and_stock_same_snapshot_cpython_only_no_native_or_quality`.

Aceite somente do oráculo F6 e seus testes CPython. Não concede aceite a RVB02–06 ou RVC01, não constitui prova do componente WebGPU nativo, de política fechada, de desempenho físico ou de qualificação do motor Automático. C/D/E, GPI, EPI/MEPI, stable e rotas públicas não foram alterados. O próximo pacote elegível é RVB02, conforme estado prospectivo.
