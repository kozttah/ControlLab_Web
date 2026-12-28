# Fase 13 — RVB06: isolação do comparador double-single (DS)

**Escopo:** diagnóstico F9, uma única lane local `0-B-audit`, sem CI, sem aceite do WP, sem resultados de GPU física, sem alterar o produto. Execução após autorização específica de isolação. A4 histórico permanece ND; a eventual causa exata no Chromium 151 do CI não foi registrada.

## Reprodução nativa local

Checkout detached `2cd883066ff36c8b6addf8dcb587c341d6737f12`, árvore `54eb63ccf8b03934ad3c671396c2a6070e3f53ea`, manifesto `b1056ccac74ed1d5f1a25d1256c259eec25f80f8d0dc3fdf5ea4aab59cadff2f`; 273 pins e reversões históricas verificados; 14/14 entradas do bundle/fixture `0-B-audit` exatamente iguais ao pré-registro A4. Chromium 158.0.8127.0 SwiftShader, Worker dedicado; não é o Chromium 151.0.7922.34 do CI. Wheel local SHA `f52ce70850d6d4b3f2a051741b794148a86542b9d0d94334c7260c3c66e44977`, Worker recompilado SHA `bb6dd266125cd8fd52b8a3a706d5f8a8a4b484ad3a2ada3be7455bd1af5c11c4`; 13 assets verificados; Rust/WASM completo não utilizado. Nenhuma alteração rastreada no momento da execução. Runner diagnóstico externo SHA `691012978cd34db3c48a7f87f90b448805a73b37632e59f4c83138a94ebb8b2d`: interceptou exclusivamente a exceção de `check_actor_epoch`, com vocabulário finito de 571 rótulos e repropagação da mesma exceção, sem modificar o cálculo ou os ACKs.

Receipt de 1074 bytes SHA256 `f5303cef5eca8b203652001e3a6c43f6bec5cf712c7284fb4b67992a3044c668`. Fonte/bundle exatos. A falha externa reproduziu `transport`, `numeric=other`, `host_persist={kind:actor,epoch:1,label:other}`, `worker_result`. Observação adicional: `GateError("critic_DS")`, primeira época, quinto minibatch (índice 1-based), `rb_numeric.py:617` e `numeric.py:34`. O campo `comparator=ordered32` é o último valor residual do laço anterior; **não é o comparador que falhou**. A asserção é uma conjunção de igualdade de sinais e um limite absoluto de magnitude de 1e-9 contra `hs[j]` raw64. Sem a matriz temporária, não foi possível reconstruir qual conjuntivo falhou, nem valor máximo observado naquele minibatch. A máscara usada já havia passado na comparação contra a máscara raw64; a margem do guard também havia passado. Dados temporários foram limpos ao encerrar a única execução. Nenhuma repetição automática.

## Inconsistência comprovada de identificação da entrada

O shader `optimal_webgpu_rvi_selective.ts::ds_hidden` inicializa `hx[i]=DS(x[i],0.)` e `hu[i]=DS(u[i],0.)`: a entrada real é FP32, promovida conceitualmente à precisão dupla; o tempo, coeficientes do grafo e limites/normalizações são dados pela dupla `physical_pair(hi,lo)` da física original. Parâmetros da rede crítica são da representação efetivamente residente. Então a testemunha DS estima H da física original, com o estado/comando realmente enviados ao dispositivo. Não estima H do estado FP64 original antes do cast.

O A4 `rb_numeric.py` usa `rawh = masked_evaluate(raw_model, x[active], actual_command.astype(f8))`, e compara magnitude DS a `hs = H(rawh)`. Entretanto `r80_numeric.compact_reference` preserva `x` em FP64, ao passo que o upload do teacher é `x.astype(f4)`. A outra referência `represented64` também não é o oráculo de magnitude DS: ela promove as **constantes FP32**, enquanto DS utiliza hi+lo das constantes físicas originais.

O histórico `webgpu_rvi_selective_train/quality_check.py::guard_oracle` já usa `masked_evaluate(raw, x1.astype(f8), u.astype(f8))` onde `x1` é a entrada real FP32, exatamente o oráculo híbrido necessário. A correção não muda a representação ou o cálculo residente, apenas compara a mesma entrada e as mesmas constantes. Os três oráculos de ciência (raw64 original, represented64 e ordered32) mantêm seus demais testes, incluindo sinais, máscaras, ramos, custos, gradientes e Adam.

## Contraprova sintética, sem treinamento

O fixture histórico público e sintético com 1534 estados FP64 e crítico histórico fixo foi avaliado por NumPy, uma vez por representação, usando comando FP32 constante `[-0.25, 0.125]`. Não houve nova busca, rollout ou treino. Foram identificadas 11 linhas válidas não terminais guardadas; todas as 11 mantiveram sinais raw64/represented64/híbrido coincidentes, mas apresentaram erro absoluto entre H raw64 e H híbrido superior a 1e-9.

Para a linha sintética de índice 7: margem FP32 `4.553795e-5` (logo guardada), erro máximo de conversão do estado `2.9673385526507445e-8`. Foi construída uma testemunha DS **ideal sintética**, dividindo H híbrido em hi e lo FP32, não uma captura de GPU. A recomposição em FP64 teve:

- magnitude absoluta versus H raw64 original `2.9013555113976963e-8`, rejeitada pelo limite histórico `1e-9`;
- magnitude absoluta versus H híbrido `7.771561172376096e-16`, aceita pelo mesmo limite;
- igualdade de todos os sinais nas três referências e no DS ideal.

Demonstra-se que o critério A4 pode rejeitar até uma reconstrução DS praticamente exata de sua entrada real; não se prova que este mecanismo foi o único motivo do minibatch observado. A nova verificação ainda pode rejeitar corretamente uma falha real do kernel.

## Proposta F9 auditor-only, não publicada nem repinada

Adicionar helper `check_critic_ds` na única asserção guardada: avaliar o oráculo híbrido independente (raw_model e entradas FP32→FP64), recusar branch híbrido inválido/terminal e divergência de sinais entre híbrido e raw64 original; manter igualdade raw64/represented64 anterior, `used==raw64`, `DS>0==used`, e magnitude absoluta DS/híbrido ≤1e-9. Separar rótulos `critic_DS_hybrid_branch`, `critic_DS_hybrid_mask`, `critic_DS_mask`, `critic_DS_magnitude`. Nenhuma tolerância foi aumentada; nenhuma máscara oriunda do candidato substitui a referência independente. Teste negativo com perturbação de 2e-9 sem troca de sinal é rejeitado; máscara/sinal incorretos também são rejeitados.

A proposta inclui 288 etiquetas diagnósticas estáticas adicionais, total 575, incluindo expansões **finitas** de nomes de oráculos e sufixos dos helpers. Teste offline de cobertura verifica rótulos literais e famílias, rejeitando mensagens arbitrárias. Isso não modifica os critérios de aceite nem a matemática; apenas o bundle diagnóstico derivado será diferente e exigirá pré-registro/pins prospectivos. Patch preparado contra A4 SHA256 `a069b371eb905e203af838b15dec95c94703a25398afecf09c2d969fdf93f4a5`, três arquivos `tests/performance/webgpu_rva_rb_short`: `rb_numeric.py`, `test_gate.py` e `derive_rb.py`. 15 testes offline passaram, 4 testes de identidade histórica/manifesto/bundle foram excluídos nesta rodada de proposta, pois os pins A4 não foram alterados; formato/Ruff/diff-check passaram. A eventual preparação do A5 deverá preservar os artefatos/pins históricos e rever as novas identidades. Nenhuma validação nativa nova nem publicação foi realizada após esta correção proposta.
