# Fase 13 · Fatia independente de composição D/E point (MAX11E–L)

## Escopo e dependências

Proposta aditiva na main sobre a revisão a3512813ef43fd46dde7b71eb107f0d63042484b, vinculada à autorização de coordenação de 21/12/2026 para organizar WorkPackages formais de cobertura e desempenho Rust/WASM. A [fatia C point](FASE_13_MAX_POINT_C.md), o [plano MAX](FASE_13_RUST_MAX.md) e todos os aceites e escopos anteriores permanecem vigentes. A primeira implementação **só começa após aceite efetivo de MAX11D**, ainda pendente na base. O seletor global e precedência COV15 não mudam: se o coordenador optar pela trilha independente já autorizada, registrar a opção, ownership, handoffs e revisão F9 independente sem forjar dependências ou status. MAX20 recebe uma dependência adicional de MAX11L; todas as quatro dependências anteriores permanecem.

Trata-se exclusivamente da VI harmônica com **crítico previamente congelado/assinado, refit separado, alvo point LQR, política MLP, seleção explícita Rust**, usando D isolado ou R+B+C+D e, após aceite dessa fatia, E isolado ou R+B+C+D+E. Pesos absolutos personalizados positivos, diferentes entre termos; peso zero não gera cálculo/crédito. Sem nova normalização, desconto, custo, tolerância, amostragem, mudanças de escopo ou contrato. Mantêm-se seleção Auto e legado, treinamento conjunto, enumeração, alvo caixa, GPI convencional/direto, demais casos e compatibilidade do ponto. Não tocar stable, SDP, WebGPU, cota/orçamento, regras de memória ou artefatos anteriores. Esta trilha **não fecha MAX06/07/11/12** (incluindo GN e otimizações ainda pendentes), COV15 ou qualificação de desempenho. Não modificar aceites históricos por resultados novos.

## Matriz obrigatória: seis positivos e duas negativas por fatia

Congelar antes dos ensaios a origem/ordem das amostras, sementes e fluxos, estados/ações/escalas e limites físicos, subpassos, DT, custo e horizonte, arquitetura, budgets, pesos de cada termo, alvo/trim/constantes, crítico e diagnóstico, tolerâncias vigentes. Distinguir **custo de estágio** e **contorno terminal**; não reutilizar inadvertidamente um fixture que altera ambos de uma vez.

| Conjunto de perdas | Custo de estágio | Contorno | Comportamento exigido |
|---|---|---|---|
| D ou RBCD / E ou RBCDE | unitário | zero | Positivo Rust e Python explícito |
| D ou RBCD / E ou RBCDE | quadrático centrado compatível na trimagem | zero | Positivo Rust e Python explícito |
| D ou RBCD / E ou RBCDE | quadrático centrado compatível na trimagem | quadrático | Positivo Rust e Python explícito |
| D ou RBCD / E ou RBCDE | unitário | quadrático | Negativa: rejeição existente, sem atribuir execução/aprendizagem ou política |

São oito cruzamentos por fatia (dois conjuntos de termos × dois custos × dois contornos), **seis positivos mais duas negativas contratuais**. terminal_lqr.build_terminal_lqr exige custo centrado compatível para contorno quadrático e rejeita unitário+quadrático; não alterar essa regra nem contornar a validação. A negativa é comparada nos dois motores e não fica escondida atrás de falta de infraestrutura nativa. Para os seis positivos verificar Auto e legado conforme comportamento atual, sem ativá-los. Fixtures adicionais independentes testemunham contato inicial, contato dentro do horizonte em endpoint, truncagem, saída física/violação, quase-fronteira e saturação; não chamar um caso de positivo de controle só porque o algoritmo retorna.

## 11E–H · D, adjunto temporal

A definição normativa de D está nas seções 10.1 e 11.2 de [Controle Ótimo Harmônico](ControlLab_Web_2.0_Controle_Otimo_Harmonico.md): a perda é a média de J_N, onde H(S,w)=1-(1-w)/(1+S(1-w)); S é a soma dos custos de estágio até primeiro contato ou horizonte, com retorno 1 no ramo inválido. A derivação no ramo suave usa H_S=(1-w)^2/[1+S(1-w)]^2 e H_w=1/[1+S(1-w)]^2. Na truncagem o crítico congelado ainda tem derivada em x físico; no contato zero a derivada terminal é zero; no contato quadrático, com q=e'Pe, W_T=q/(1+q), ∇W_T=2Pe/(1+q)^2 nas coordenadas livres e zero nas referências congeladas. Usar a regra de ramo ativo sem diferenciar testes de contato/domínio, não impor desconto nem inventar outro retorno. O adjunto propaga por RK4, custo trapezoidal, dependência da política no estado, escalas físicas e parâmetros compartilhados, sem apagar a dependência terminal quando ativa.

A implementação existente em actor_loss_bptt.py tem referência escalar e _block batelado; reverse_objective.adjoint_problem_score fornece callback quadrático e reverse_gpi_rk4.harmonic_hold_vjp seleciona esse callback no endpoint em contato, substituindo a cauda de truncagem. Assim, a inicialização escalar de cotangente nulo no stop_value **não demonstra por si só um bug**: no último hold o callback fornece a derivada de fronteira, e uma origem já absorvida não depende de ação. Não editar essa referência por hipótese. Testar contato em uma e várias retenções, valores e gradientes analíticos/FD fora de quinas. Somente mediante discrepância reproduzida permitir correção estritamente delimitada D point, documentando a causa e comparando a referência independente com Python e Rust, preservando semântica zero, caixa, histórico e outros métodos. Não usar uma referência comprovadamente defeituosa para aprovar equivalência.

F6 deve reutilizar retenção RK4 e classificação elipse/domain dos módulos existentes (actor_loss_bptt, harmonic_batch, ellipsoid_vi, reverse_objective, reverse_gpi_rk4, actor_network, terminal_runtime). A fita deve repropagar exatamente a mesma sequência de endpoint, custo, identidade e ramo na direção reversa. Validar esses resultados antes de acumular adjuntos; em caso de ambiguidade/repropagação falha, repetir o bloco/origem integral pela referência escalar, sem dupla contribuição ou crédito nativo fictício. Violação invalida a trajetória toda: J=1 e VJP=0, inclusive prefixo. Evitar computação após contato, não substituir elipse por caixa. Propagação por pesos compartilhados e entrada deve incluir escalas da normalização e tanh. Comparar valor, ramos, ações/estados/custos por passo preservando ordem, gradientes completos de todos os parâmetros, combinação ponderada e pelo menos uma atualização Adam, inclusive cenário de D não nulo sem R/B/C; validar FD central em trecho suave (mesma sequência de contatos/ativação), oráculo escalar/analítico em fronteiras, não derivar a troca de ramo. Testar cancelamento antes do gradiente/Adam e retenção do crítico anterior.

Contadores distintos do termo D devem demonstrar linhas RK4 do percurso concluído, retenção/repropagação efetivamente utilizadas no adjunto de D, terminal da própria trajetória, VJP temporal físico/ator e VJP dos parâmetros do ator, além dos fallbacks e linhas host. Tratar contato inicial sem percurso como legítimo, sem contar trabalho que não ocorreu. Marcadores, export presente, teacher, R/B/C, terminal isolado, diagnóstico ou contadores de mera tentativa não substituem prova D. Subcontagens inteiras e limitadas pelos agregados físicos reais do mesmo estágio; totais reconciliados conforme a agregação do RPC/bridge. Não atribuir proposta GN ao D.

## 11I–L · E, estimador por razão de verossimilhança

Referências existentes: harmonic_score.reinforce_rollout, harmonic_score_batch.reinforce_rollout_batched e ScoreTransitions; ellipsoid_gpi.EllipsoidGPI e ellipsoid_vi já classificam transições point com retenção. Reutilizar os kernels point aplicáveis e adaptar o trabalho de transições de score sem transformar a rotina em GPI, sem violar condição do método harmonic_vi, sem substituir/resetar o mapa de contadores capturado por adaptadores/closures nativos. Contadores de teacher, D e E não se misturam; usar diferenças antes/depois de trabalho efetivamente concluído de E. Preservar rejeições/custos escalares e classificação/fallback da elipse.

Cada origem tem RNG independente derivado de SeedSequence por seed, stream e índice da origem, preservando ordem, consumo mesmo quando outras origens morrem, partição de lote, prefixo e corte no primeiro contato/violação/horizonte. Antes da tanh z=μ+σξ e comando físico limitado pelo mapa médio/meia-largura e clipping original. Usar o z efetivamente amostrado (ruído efetivo (z-μ)/σ), log-densidade gaussiana pré-tanh e baseline destacado H(S_t,w(x_t)); J usa a mesma composição harmônica e contorno terminal zero/quadrático validado, crítico truncado e valor 1 no ramo inválido. A perda é média por **trajetória** da soma temporal de (J-baseline) log p(z|x); na diferenciação fixar z, estados, retorno e baseline. **Não** diferenciar trajetórias estocásticas, amostras, crítico/LQR ou baseline; sem ∇LQR no estimador E, mesmo contorno quadrático. Violação mantém termos score das etapas amostradas conforme estimador original, distinguir D (VJP zero da trajetória inválida). Origem já absorvida não consome ação/ruído e tem gradiente zero. RNG, prefixos, retornos, log-densidade/baseline e qualquer custo/classificação host permanecem explicitamente discriminados; não alegar full Rust.

Testar streams independentes, repetibilidade e invariância por bloco com a mesma origem/seed/stream, poda de ativos, clip/saturação, contato de origem sem consumo, contato em endpoint, truncagem, violação e cancelamento antes da acumulação. Testemunhar mesmos estados, z, ações físicas, flags, custos, retorno/base/logp/advantage e contagem; FD do log-density bruto com amostras z, estados, retornos e baseline fixos (não reamostrar durante FD), confrontar contra expressão independente ∂_μ log p=(z-μ)/σ² e VJP de todos os parâmetros. Comparar perda isolada, combinação RBCDE ponderada, normas/gradientes e Adam. Testemunhar E isolado, nenhum crédito do D, e RBCDE com atribuição D e E distinta no mesmo estágio. Provar chamadas/conclusões do caminho C/D/E realmente selecionado e LQR na etapa correta, contadores de transições score e VJP pré-tanh próprios de E, contadores host de RNG/retornos e fallback. Sem gradiente de densidade após squash, sem nova distribuição, sem normalizar por número de passos, sem omitir falhas.

## Pacotes e verificação

PROJECT_STATE.json contém a sequência executável, allowed_paths, origin_ref e comandos completos de aceite. Cada predecessor é o anterior na tabela (11E depende MAX11D; 11I depende 11H; 11L torna-se pré-requisito adicional de MAX20). Os novos arquivos de testemunha dedicados estão **planejados, ainda não existentes** na base; os comandos falham se faltarem, não assumem implementação. Os demais arquivos de regressão, scripts e alvos npm indicados foram verificados na árvore base.

| Pacote | Frente | Escopo |
|---|---|---|
| 11E-F6-POINT-D | F6 | Núcleo D/RBCD point, testes analítico/FD, retenção+fallback, gradientes/Adam, compatibilidade Python/native. |
| 11F-F1-POINT-D | F1 | Capacidade interna versionada D/RBCD, rota refit explícita restrita; ausência/versão errada, snapshot errado e contadores insuficientes devem falhar honestamente. |
| 11G-F7-POINT-D | F7 | Worker/ponte D e LQR, capacidade real, limites/leases/cancelamento; preservação de C/RB e rotas antes aceitas. |
| 11H-F9-POINT-D | F9 | Oráculo independente, Worker real, corpus D verificável, comparação principal/auxiliar e integração de gate padrão. |
| 11I-F6-POINT-E | F6 | Núcleo E/RBCDE point, RNG/score destacado, VJP pré-tanh, retornos/gradientes/Adam com oráculo independente. |
| 11J-F1-POINT-E | F1 | Capacidade interna versionada E/RBCDE com requisitos dos termos ativos, rejeição de capacidades/provas falsas, sem alterar Auto. |
| 11K-F7-POINT-E | F7 | Worker/ponte E/LQR, score transitions e VJP pré-tanh reais, cancelamento e preservação D/C/RB. |
| 11L-F9-POINT-E | F9 | Oráculo independente, Worker real, corpus E verificável, D/C/RB regressões, gate padrão; dependência adicional de MAX20. |

**F6** (cada fatia): mínimo 12 casos dedicados não saltados, incluindo seis positivos + duas negativas matriciais, FD/analítico em ramo suave, origens absorventes e invalidez (prefixo válido seguido de violação), combinação não unitária, fallback/cancelamento e uma atualização Adam. A contagem mínima não substitui a cobertura individual, nem autoriza usar resultados nativos como expected. F6 cria testes só em sua área, sem reescrever oráculos/fixtures ouro/tolerâncias F9. Retrocompatibilidade: testes R/B/C, D/E caixa, GPI direto e convenções de custo/terminal já aceitos. Se um algoritmo exigir correção de ciência, registrar testemunha de falha/referência independente e decisão F9; não apagar aceites.

**F1**: mínimo 12 casos novos não saltados por fatia, oito da matriz (experimental no contexto interno), versão/capacidade incompleta ou ABI ausente, snapshot/assinatura incompatível, falsos contadores/etapa, Auto/legado/rota não suportada. Capacidade D/E versionada e ativada apenas com funções realmente ligadas e prova de trabalho por termo ativo no mesmo estágio; Rust explícito não deve retornar sucesso com apenas auxiliares quando solicitada uma rota principal suportada; em combinações ainda não suportadas preservar fallback anterior honesto (inclusive híbrido terminal/diagnóstico auxiliar), sem alegar execução principal. Rejeitar soma global inconsistente, subcontagens maiores que agregados, contadores de termo em outra etapa ou contagens inventadas. Não criar contrato público novo ou serializar handles.

**F7**: mínimo 13 casos novos não saltados (oito matriciais, quatro negativas reais de backend: domain/terminal/kernel crítico de adjunto retido ou VJP pré-tanh/HTTP 404, e cancelamento/retry). Worker real, Chromium, módulo e ABI efetivos; testar cada negativo com navegador/contexto isolado, evitar Playwright síncrono aninhado, testar recuperação do crítico e mesma sessão na prova de cancelamento. Para Rust forçado, erro sem resultado/efeito colateral em capacidade não disponível; para Auto/legado conservar comportamento original. Testes positivos verificam crítico congelado, termos por etapa, paridade com Python explícito e prova nativa. O build oficial precede unitário F7 pois a suíte lê o WASM compilado no target Rust antes dos testes (não substituir por mock); typecheck e testes ponte não substituem navegador. Manter regressões reais R/B, C e D (na fatia E). Não mudar storage/contrato nem promover Auto.

**F9**: mínimo 14 casos reais não saltados por fatia, os oito matriciais, quatro negativas reais, cancelamento/retry e um caso dedicado de rota não suportada/fallback honesto. Comparação Python explícito por caso sobre o mesmo crítico assinado, Auto/legado nos seis positivos; confrontar campos e normas de gradiente quando expostos, valores/pesos/ações/traços, admissibilidade, chegada/permanência, custo e parada, sem afirmar identidade não medida. Oráculo offline independente nos novos testes dedicados além dos oráculos existentes. Verificar capacidade/contadores de cada termo principal no mesmo estágio do LQR, distinguir teacher e diagnóstico; subcontagens limitadas e globais iguais à soma por etapa conforme contrato. Comprovar que pesos/assinatura e identidade crítica não mudaram e falhas não geram política, mesmo em retry. Verificar regressões históricas C/RB e D/E caixa e não alterar estado do projeto antes dos gates. A negativa quadrático+unitário não recebe crédito nativo. Aceitação funcional não é qualificação de desempenho; sem razão de aceleração nova, Auto ou extrapolação numérica para toda a bancada.

**Corpus, pin e CI D/G**: produzir dados reais após cada etapa, não expected gerados pelo motor testado. Reutilizar procedimento comprovado na fatia C: produtor em tests/wasm, verificador em tests/performance, corpus ausente/incompleto reprova; evidência suficiente para replay científico (DTO canônico/hash, configuração, pesos do crítico congelado e ambos motores, trajetórias, contadores, erro/recusa, ordem, manifests/Worker/WASM/wheel/app, fonte/árvore; bruto no artefato autorizado, resumo público sanitizado sem pesos brutos, dados/IDs privados ou paths de executor). Fixar por fora do teste o commit/árvore candidato efetivamente revisado e hash do manifesto após build oficial verificado; verificar todos os ativos e tamanhos/hashes; diretório de evidência novo, sem sobrescrever corpus anterior. O pin não é derivado silenciosamente dentro do teste; o runner/CI confiável fixa e registra os valores e testa a correspondência antes dos RPCs. Para reproduzir em checkout revisado, executar build oficial, verificar integridade, conferir SHA esperado e árvore, criar pin JSON com source_sha, source_tree, manifest_sha256 e exportar as variáveis C existentes e as novas:

- C (existentes): CONTROLLAB_MAX11D_PIN, CONTROLLAB_MAX11D_EVIDENCE.
- D: CONTROLLAB_MAX11H_PIN, CONTROLLAB_MAX11H_EVIDENCE.
- E: CONTROLLAB_MAX11L_PIN, CONTROLLAB_MAX11L_EVIDENCE.

Cada PIN aponta ao JSON congelado do build corrente; cada EVIDENCE aponta a diretório distinto, inicialmente ausente. Em execução F9 D preparar C+D; em E preparar C+D+E. Usar o formato validado em C, mas evidência por fatia e fonte atual; não reaproveitar corpus histórico para aprovar nova fonte. Os comandos de aceite assumem pin externo preparado pelo runner autorizado; o runner verifica SHA/tree e manifesto do build oficial antes da suíte (a nova compilação no comando deve reproduzir o hash). D e E também executam casos anteriores e seus verificadores, sem retirar os gates. Integrar novos testes no gate padrão somente após diagnóstico isolado real e revisão independente, preparando nos jobs D/G pins externos e diretórios vazios **sem retirar testes ou mudar seleção/semântica de scripts/ci_gate.py**. Gate padrão final D/G/A–G e artefato servido verificados antes de marcar aceite F9. Ordem D/G existente (tests/wasm antes de tests/performance) permite produzir corpus e verificá-lo no mesmo job. Se a infraestrutura não puder cumprir o gate, registrar bloqueio sem sucesso simulado, sem promoção de Auto e sem repetir indefinidamente.

Todos os comandos coletam JUnit dos casos novos, validam número mínimo e ausência de skips/failures/errors; F9 confere as testemunhas, não só a contagem. Handoff Apêndice E por pacote, autor separado do revisor; status só após prova real e revisão. Os passos não antecipam a aceitação de MAX11D, nem alteram orçamento, gates, documentação/dados históricos ou stable. MAX20 mantém todas as dependências anteriores e aguarda 11L; critérios MAX17/18 e COV15 conservados.

## Adendo operacional MAX11K/L · ativação atômica de E

A ativação de E/RBCDE no Worker (11K) torna obsoleta somente a testemunha de
fallback de E/RBCDE do MAX11H. Na execução **corrente**, a F9 (11L) substitui
essas duas combinações por DE/CDE, ainda não suportadas segundo a seleção
exata vigente. Alterar exclusivamente as combinações e sua ordem na
testemunha produtora e no validador de
`tests/wasm/test_rust_max_point_d.py`. Manter custo/terminal quadráticos,
crítico assinado congelado, número de casos e braços, paridade científica,
contadores por etapa e exigência de principal Python + auxiliares Rust,
sem crédito principal fictício. A testemunha CD/CE de MAX11D permanece
inalterada; todos os aceites e corpora históricos (inclusive E/RBCDE
anteriores à ativação) são imutáveis, reproduzíveis na revisão original
e não substituem evidência atual.

O 11K permanece sob F7; a manutenção delimitada de testemunha acima
pertence exclusivamente à F9 no 11L. Preservar ambos os comandos de aceite,
dependências, mínimos, oráculos, negativas, cancelamento/retry, Auto/legado
e requisitos de handoff. A prova isolada do 11K precede a publicação.
Preparar uma árvore candidata combinada 11K+11L, com revisão F9
independente, os seis positivos E/RBCDE e duas negativas contratuais,
testemunhas de fallback atualizadas e regressões anteriores. Não publicar
11K sozinho na main se o gate histórico conhecido falharia. É permitido
criar commits candidatos separados, sem atualizar a referência main,
preservando autoria e ownership, e executar diagnóstico real por workflow
autorizado que fixe fonte/árvore/manifesto e não promova/publice release.
Não desabilitar ou contornar CI e não alterar stable.

Para a árvore combinada, gerar pins externos C/D/E idênticos ao build
oficial corrente e corpora C/D/E distintos e novos, sem reaproveitamento.
Executar os comandos completos de ambos os pacotes e gate real de
regressão isolado, sem skips/falhas/erros, e exigir revisão independente
dos registros, hashes, identidade assinada, proveniência principal e
auxiliar por etapa, incluindo E isolado e RBCDE composto. Somente após
essa prova publicar a cadeia de commits revisada em uma atualização de
main, mantendo handoffs separados e status pendentes até o CI padrão
A–G (D/G com as três evidências correntes) e os bytes da preview servida
serem verificados. Registrar os aceites 11K, depois 11L, conforme as
dependências e evidências efetivas, sem alterar retroativamente aceites
anteriores. Não alterar critérios de desempenho, Automático, seleção
de suites em scripts/ci_gate.py ou política de release.
