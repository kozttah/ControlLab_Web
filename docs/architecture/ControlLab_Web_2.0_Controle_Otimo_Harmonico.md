# Bancada de controle ótimo
_Subtítulo: Proposta técnica para a bancada · ControlLab Web 2.0 · v0.3 · referência da Fase 2_

## 1. Objetivo e jornada

A bancada permite formular e resolver um problema **monoobjetivo de horizonte infinito**, com chegada a um alvo absorvente, usando o método semi-lagrangiano com transformação harmônica para a **HJB estática**. A política calculada é estacionária. A duração escolhida na simulação serve apenas para observar essa política em malha fechada. É uma ferramenta de ensino, estudo e demonstração do grupo. A primeira versão roda integralmente em **Python no Pyodide**, no Web Worker do ControlLab, sem Numba, motor alternativo ou módulo Wasm adicional. Este documento trata apenas da bancada de controle ótimo. A [fila da Fase 2](ControlLab_Web_2.0_Fases_WorkPackages.md#fase-2--bancada-de-controle-ótimo-harmônico) define os pacotes, suas dependências e o aceite; não altera a arquitetura geral do ControlLab.

A tela segue a lógica da bancada de obtenção de modelos fuzzy: **declarar variáveis → escrever o modelo → definir o problema → resolver → simular**. Organizar em cinco blocos, nessa ordem:

1. **Estados e ações:** nomes únicos, unidades opcionais, limites inferior e superior. Entre 1 e 5 estados; limites finitos e estritamente ordenados. Os nomes entram no editor por uma lista de símbolos.
2. **Dinâmica:** uma expressão para cada derivada, com validação dimensional e prévia formatada. Modelo contínuo autônomo em x e u; começar com exemplos de dinâmica afim em u. Se aceitar formas gerais, distingui-las do perfil coberto pela análise de convergência do artigo. Sem importação ou execução de Python/JavaScript do usuário.
3. **Alvo e custo:** região-alvo fechada dentro do domínio, inicialmente uma caixa por intervalos (centro e tolerâncias podem ser o formulário padrão). Editor escalar opcional para ℓ(x,u). Campo vazio significa **ℓ = 1, tempo mínimo**, anunciado antes de rodar.
4. **Malha e cálculo:** escolher uniforme ou adaptativa; informar passo Δt da síntese e resolução de ações por entrada. A prévia mostra nós, ações conjuntas, trabalho estimado, memória estimada e alertas. Executar, acompanhar e cancelar sem travar a interface.
5. **Resultados e simulação:** consultar a evolução do cálculo; informar x₀ e tempo máximo de simulação; traçar todos os estados e comandos. Permitir várias condições iniciais sem recalcular a política.

**Entradas declarativas.** Reaproveitar os padrões de UX da bancada fuzzy, não sua semântica. Usar uma gramática matemática restrita, com funções permitidas e árvore de expressão validada. Respeitar vírgula decimal nos campos pt-BR sem ambiguidade com separadores; símbolos não definidos, domínios inválidos e resultados não finitos têm diagnóstico no campo. O problema aceito deve ter alvo representado pela discretização; sinalizar se o alvo for menor que a resolução, sem deslocá-lo ou ampliá-lo às escondidas.

## 2. Horizonte infinito e HJB estática

O problema de síntese tem **horizonte infinito, sem instante final prescrito**. O alvo G é absorvente: ao entrar nele, encerra-se a evolução relevante e o custo posterior é zero. Para uma chegada admissível, a integral de horizonte infinito coincide com a integral até o primeiro instante de entrada τ, que depende da trajetória, não de um prazo escolhido na interface. Antes da chegada, x deve respeitar o domínio X e u a caixa de atuação U. Atribui-se custo infinito à não chegada, conforme a formulação adotada.

> ẋ = f(x,u),     J(x₀,u) = ∫₀^τ ℓ(x(t),u(t)) dt
> H(J) = J/(1+J),     V̄(x) = H(V(x)),     H(+∞) = 1

Aqui V é o valor ótimo, função apenas do estado. A condição de contorno é V̄ = 0 no alvo. A derivação e as propriedades citadas se referem a essa **HJB estática**; a bancada não resolve HJB dependente do tempo nem síntese de horizonte finito.

**Contrato do custo:** ℓ finito, Lipschitz em x e u no domínio relevante, convexo em u para cada x, e estritamente positivo fora do alvo para toda ação admissível. Para alegar estimativas que dependam de um piso uniforme, registrar ℓ ≥ ℓmin > 0 onde a análise o requer. Positividade pontual não assegura esse piso em uma região que se aproxima da borda do alvo. A dinâmica deve ser bem definida e Lipschitz em x uniformemente nas ações admitidas, com regularidade em u no perfil analisado.

**Verificar sem prometer prova automática.** Oferecer primeiro o custo de tempo mínimo e o modelo **c + r(x) + uᵀRu**, com c > 0, r ≥ 0 e R simétrica semidefinida positiva por construção ou validação. Para expressões livres, inspecionar a sintaxe e avaliar amostras iniciais, nós e transições usadas. Se houver custo não positivo fora do alvo, não finito ou contraexemplo claro de convexidade, interromper e mostrar o ponto. Sem certificado estrutural, rotular as propriedades globais como hipóteses declaradas pelo usuário. Não somar piso, limitar ou corrigir o custo sem mostrar a mudança de problema.

**Por que a positividade importa.** Para custo integrado g > 0, a atualização harmônica atenua diferenças quando o valor interpolado está afastado de 1. O fator local se aproxima de 1 junto à saturação. Assim, não anunciar contração uniforme em todo [0,1] nem conclusão de otimalidade com base só na média ou no resíduo de uma política fixa. A convexidade de ℓ em u é hipótese do problema; não torna automaticamente convexo o funcional de Bellman. Na versão inicial, a escolha da ação pode ser feita sobre uma grade finita e explicitada ao usuário.

**Leitura do valor.** Zero no alvo; valores entre zero e um representam custo estimado, e 1 indica saturação na representação. O inverso V = V̄/(1−V̄) só é utilizável quando V̄ < 1 e pode ser numericamente sensível perto de 1. Não apresentar V̄ como segundos, energia ou probabilidade de chegar.

## 3. Síntese semi-lagrangiana e malhas

**Trapezoidal implícito na síntese.** Manter u constante no passo e usar as equações (8) e (9) do artigo de Campos, Neto e Macharet tanto para o custo integrado quanto para o próximo estado. O usuário fornece a taxa ℓ, não g já multiplicado por Δt. Para ℓ = 1, g = Δt no passo completo.

> x⁺ = x + (Δt/2)[f(x,u) + f(x⁺,u)]
> g(x,u) = (Δt/2)[ℓ(x,u) + ℓ(x⁺,u)]

**Bellman estacionário.** Avaliar a expressão abaixo para cada ação admissível e escolher o menor valor. I[V̄](x⁺) é o valor harmônico interpolado no próximo estado; g(x,u) é o custo do passo, definido acima. A iteração busca o ponto fixo dessa atualização, com o valor no alvo fixado em zero.

> Tₕ[V̄](x) = mínᵤ { 1 − (1 − I[V̄](x⁺)) / [1 + g(x,u)(1 − I[V̄](x⁺))] }

Na hipótese de um modelo afim no estado, usar a solução algébrica equivalente quando disponível; caso geral, resolver a equação implícita e conferir o resíduo do passo. Não trocar por Euler ou RK4 quando falhar. Mostrar a falha e sugerir redução de Δt. Fixar e documentar a regra de chegada e de saída do domínio no esquema. Na primeira versão, usar alvo nodal absorvente; transições não admissíveis não recebem extrapolação. Tratar resolução ruim perto da borda do alvo por diagnóstico/refinamento, não por mudança silenciosa do alvo.

**Iteração de política.** Avaliar a política fixa até a tolerância ou limite interno; melhorar pela minimização do operador sobre as ações admissíveis. A regra instantânea baseada no gradiente não substitui a minimização semi-lagrangiana em um passo finito. Usar interpolação positiva com pesos somando um. Fixar desempate determinístico, de preferência manter a ação atual no empate. Registrar estabilização de política, resíduo interno, resíduo global nodal, ciclo, limite e cancelamento separadamente. Se não convergir, rotular o resultado parcial e não reaproveitá-lo como resultado convergido.

**Uniforme.** Usuário define um número de pontos por estado. A malha de partida é o produto cartesiano dos eixos; uma subdivisão simplicial com interpolação baricêntrica é a referência proposta para aproximar o esquema do artigo. O passo temporal, a resolução de ações e a malha espacial são controles diferentes.

**Adaptativa, inspirada em Grüne.** Partir de malha grossa; resolver; estimar por célula o defeito |I[V̄](x) − Tₕ(I[V̄])(x)| em amostras fora dos nós, onde Tₕ é o Bellman ótimo discreto, não o operador da política fixa. Refinar células marcadas mantendo conformidade; prolongar os valores para iniciar a próxima rodada. Parar por tolerância do indicador, limite de memória/nós, nível máximo ou cancelamento. A referência de Grüne usa desconto e cota própria; aqui o indicador é de refinamento até que se valide uma cota para o operador harmônico. A variante 2D usa refinamento local por triangulação de Delaunay. Em 1D e 3D, usa-se uma extensão tensorial não uniforme, mantendo o estêncil de d+1 vértices: amostram-se o centro e dois pontos por eixo em cada célula; a variação do defeito orienta a direção, e o defeito ponderado pelo volume, por nó adicional, ordena os intervalos a dividir. O maior defeito amostrado continua sendo o indicador de parada. Em 3D, os novos nós em cada eixo se propagam pelo plano correspondente; não se trata de uma octree. Preserve os limites simultâneos de nós, pares nó–ação e memória antes de alocar. Por enquanto, 4D e 5D permanecem uniformes.

## 4. Resultado, gráficos e simulador

**Histórico da síntese.** Eixo horizontal: número da iteração externa de política. Eixo vertical: média nodal de V̄, sempre entre 0 e 1 com estados-alvo e saturados contabilizados conforme a convenção registrada. Mostrar em painel associado o resíduo e a fração de nós saturados, além do número de nós/ações, rodadas de refinamento e motivo da parada. Na adaptativa, separar os trechos por malha e, se possível, sobrepor uma média em pontos de sondagem fixos. Adicionar nós muda a média nodal mesmo sem mudança equivalente da função: não comparar rodadas só por essa curva.

**Função valor em 2D.** Curvas de nível e bandas de V̄(x₁,x₂) em passos de 0,1, na escala fixa de 0 a 1. Usar os segmentos da interpolação linear dos triângulos, sem suavização cúbica nem troca da malha do solver. Nas malhas acima do orçamento de visualização, amostrar a mesma função interpolada em até 65×65 pontos e identificar o gráfico como aproximado. Sobrepor alvo, condição inicial e trajetória quando houver. Na adaptativa, permitir visualizar seus elementos quando a geometria cabe nesse orçamento. Em dimensões maiores, manter apenas os diagnósticos globais no primeiro escopo, sem prometer gráficos da função inteira.

**Simulação nominal.** Usuário informa x₀ e o tempo máximo de observação, em segundos. Esse tempo não entra no cálculo do valor nem da política estacionária. Interpolar V̄ em x₀ somente dentro da malha. Se V̄(x₀) < 1 e houver política aplicável, rodar a simulação; se x₀ já estiver no alvo, marcar chegada em t = 0. Próximo da saturação, avisar que valor finito não certifica chegada. Se V̄(x₀) = 1, o ponto estiver fora do domínio ou não houver ação válida, informar o motivo sem extrapolar nem declarar inalcançabilidade do sistema contínuo.

**Regra de realimentação.** Para o primeiro perfil, recomputar apenas a escolha gulosa local entre as ações discretas usando a função valor pronta; não resolver de novo a HJB. Assim o comando pertence ao catálogo de ações e o gráfico mostra patamares. Deixar explícita essa regra e distingui-la de interpolar a política nodal. Segurar o comando entre amostras da lei, usar um integrador de simulação independente, por exemplo RK4 com subpassos, e registrar o passo e o método. Encerrar por entrada no alvo, tempo solicitado, saída do domínio, ação inválida, falha numérica ou cancelamento. Apresentar estados e ações com unidades, limites, valor em x₀, custo acumulado e tempo/motivo de parada. Não estender a trajetória além da chegada sem uma lei terminal definida.

**Registro no Workspace.** Guardar entradas, revisão da dinâmica, custo, alvo, Δt, regras discretas, malha, tolerâncias, política ou valor, e diagnósticos. Registrar também quais opções foram usadas na simulação. Respeitar o teto de tamanho do projeto e permitir exportar só a configuração quando os resultados forem grandes. A reabertura deve reproduzir o ensaio ou explicar o que precisa ser recalculado.

## 5. Limites e critérios de aceite

**Orçamento antes de alocar.** Aplicar, simultaneamente, até 5 estados e tetos de nós, ações e tamanho dos estênceis. Mostrar produto de pontos por dimensão, ações conjuntas e estimativa conservadora de memória. Incluir índices, pesos, custos, valores anterior/novo, política, temporários, buffers e overhead do navegador. Medir o pico total atribuível à página e aos Workers, com meta **abaixo de 2 GB**, usando teto operacional mais baixo e um perfil móvel próprio. Acima do orçamento, indicar como reduzir a grade. Mesmo em 5D, não prometer qualquer resolução. Evitar duplicar a malha entre interface e Worker.

**Aceite independente (F9).** Começar com um integrador 1D em tempo mínimo, de valor analítico conhecido, e um caso 2D com dinâmica dependente de x e custo não constante. Testar isoladamente a solução trapezoidal e a quadratura; ℓ constante, por si só, não distingue regras de quadratura. Comparar refinamento uniforme e adaptativo contra referência fina, com sondagem fora dos nós. Exercitar um caso acoplado até 5D para definir o teto prático. No navegador, verificar erro de entrada, custo inválido, alvo não representado, ponto saturado, trajetória até o horizonte e saída precoce, cancelamento, recusa de memória e reabertura. Registrar tolerâncias e oráculos antes de paridade. Mostrar tempo completo, pico medido, dispositivo, versão e motivo de parada.

### Referências de trabalho

- [Campos, Neto e Macharet · transformação harmônica e esquema semi-lagrangiano, §3.1.1 e Apêndice A](https://arxiv.org/html/2403.16859v4#S3.SS1.SSS1).
- [Lars Grüne · An adaptive grid scheme for the discrete Hamilton-Jacobi-Bellman equation, Numerische Mathematik, §§2–3](https://epub.uni-bayreuth.de/id/eprint/5439/).
