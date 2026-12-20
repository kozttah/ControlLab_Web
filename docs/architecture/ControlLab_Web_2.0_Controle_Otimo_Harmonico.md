# Bancada de controle ótimo
_Subtítulo: Proposta técnica para a bancada · ControlLab Web 2.0 · v0.7 · Fases 2 e 5–10_

## 1. Objetivo e jornada

A bancada permite formular e resolver um problema **monoobjetivo de horizonte infinito**, com chegada a um alvo absorvente, usando o método semi-lagrangiano com transformação harmônica para a **HJB estática**. A política calculada é estacionária. A duração escolhida na simulação serve apenas para observar essa política em malha fechada. É uma ferramenta de ensino, estudo e demonstração do grupo. A primeira versão roda integralmente em **Python no Pyodide**, no Web Worker do ControlLab, sem Numba, motor alternativo ou módulo Wasm adicional. Este documento trata apenas da bancada de controle ótimo. A [fila das Fases 2 e 5](ControlLab_Web_2.0_Fases_WorkPackages.md) define os pacotes, suas dependências e o aceite; não altera a arquitetura geral do ControlLab.

A tela segue a lógica da bancada de obtenção de modelos fuzzy: **declarar variáveis → escrever o modelo → definir o problema → resolver → simular**. Organizar em cinco blocos, nessa ordem:

1. **Estados e ações:** nomes únicos, unidades opcionais, limites inferior e superior. De 1 a 5 estados com malha. De 6 a 20, oferecer a opção aproximada sem malha da seção 6 após o aceite da Fase 5. Usar limites finitos e estritamente ordenados. Os nomes entram no editor por uma lista de símbolos.
2. **Dinâmica:** uma expressão para cada derivada, com validação dimensional e prévia formatada. Modelo contínuo autônomo em x e u; começar com exemplos de dinâmica afim em u. Se aceitar formas gerais, distingui-las do perfil coberto pela análise de convergência do artigo. Sem importação ou execução de Python/JavaScript do usuário.
3. **Alvo e custo:** região-alvo fechada dentro do domínio, inicialmente uma caixa por intervalos (centro e tolerâncias podem ser o formulário padrão). Editor escalar opcional para ℓ(x,u). Campo vazio significa **ℓ = 1, tempo mínimo**, anunciado antes de rodar.
4. **Método e cálculo.** Em 6–20D usar a prévia amostral da seção 6. Em 1–5D escolher uniforme ou adaptativa; informar passo Δt da síntese e resolução de ações por entrada. A prévia mostra nós, ações conjuntas, trabalho estimado, memória estimada e alertas. Executar, acompanhar e cancelar sem travar a interface.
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

**Orçamento em malha antes de alocar.** Aplicar, simultaneamente, até 5 estados e tetos de nós, ações e tamanho dos estênceis. Mostrar produto de pontos por dimensão, ações conjuntas e estimativa conservadora de memória. Incluir índices, pesos, custos, valores anterior/novo, política, temporários, buffers e overhead do navegador. Medir o pico total atribuível à página e aos Workers, com meta **abaixo de 2 GB**, usando teto operacional mais baixo e um perfil móvel próprio. Acima do orçamento, indicar como reduzir a grade. Mesmo em 5D, não prometer qualquer resolução. Evitar duplicar a malha entre interface e Worker.

**Aceite independente (F9).** Começar com um integrador 1D em tempo mínimo, de valor analítico conhecido, e um caso 2D com dinâmica dependente de x e custo não constante. Testar isoladamente a solução trapezoidal e a quadratura; ℓ constante, por si só, não distingue regras de quadratura. Comparar refinamento uniforme e adaptativo contra referência fina, com sondagem fora dos nós. Exercitar um caso acoplado até 5D para definir o teto prático. No navegador, verificar erro de entrada, custo inválido, alvo não representado, ponto saturado, trajetória até o horizonte e saída precoce, cancelamento, recusa de memória e reabertura. Registrar tolerâncias e oráculos antes de paridade. Mostrar tempo completo, pico medido, dispositivo, versão e motivo de parada.

### Referências de trabalho

- [Campos, Neto e Macharet · transformação harmônica e esquema semi-lagrangiano, §3.1.1 e Apêndice A](https://arxiv.org/html/2403.16859v4#S3.SS1.SSS1).
- [Lars Grüne · An adaptive grid scheme for the discrete Hamilton-Jacobi-Bellman equation, Numerische Mathematik, §§2–3](https://epub.uni-bayreuth.de/id/eprint/5439/).

## 6. Fase 5 · Controle aproximado sem malha, de 6 a 20 estados

**Decisão de produto em planejamento.** Oferecer “Sem malha · aproximação por ator e crítico” com adesão explícita em 6 ≤ n ≤ 20. Conservar o caminho em malha de 1 a 5 e os projetos salvos. Recusar n > 20 antes de alocar. O limite de dimensão é de interface. A viabilidade e a qualidade dependem do problema e do dispositivo. Os requisitos de nós, catálogo de ações, interpolações, mapas e política nodal das seções 3–5 são específicos da malha. Permanecem a gramática segura, a validação do domínio, o alvo, a positividade do custo, o orçamento de memória e as causas de interrupção.

### 6.1. Transição, transporte e duas redes

Normalizar estados por centro e semiamplitude do domínio. Para cada estado de colocação fora do alvo e comando constante na caixa U, obter $y=F_h(x,u)$ por RK4 com subpassos e calcular $g=h[\ell(x,u)+\ell(y,u)]/2$. Validar também os estágios e registrar a convenção de chegada amostrada. Cobrar o último passo inteiro até o primeiro contato amostrado. A simulação independente deve permitir conferir a sensibilidade aos subpassos. Preservar os integradores da implementação em malha.

Para $w=V/(1+V)$, o transporte de um custo adicional é

$$
H_g(w)=\frac{w+g(1-w)}{1+g(1-w)},\qquad
Q_\theta(x,u)=H_g(w_\theta(y)),\qquad
T^\pi w_\theta(x)=Q_\theta(x,\pi(x)).
$$

Impor $w=0$ no alvo, inclusive ao consultar a rede. Descartar transições inválidas antes da minimização. Se a política fixa for inválida, aplicar sentinela 1 e contar o evento. Se todas as tentativas falharem, marcar “sem candidato admissível”, excluir da regressão do ator e usar 1 no crítico. Isso não prova inalcançabilidade. Separar custo inválido ou falha numérica de ausência de candidato.

Usar MLPs independentes com duas camadas ReLU de 32 unidades como ponto de partida. Crítico escalar $w_\theta=\sigma(s_\theta)$ e ator $\pi_\phi=m_u+D_u\tanh a_\phi$, com centro e semiamplitudes da caixa. Só centralizar logits no equilíbrio quando a ação correspondente for conhecida e compatível com o mapa. Para entrada d e saída p, contar $(d+1)32+33\cdot32+33p$ parâmetros por rede. Exigir menos parâmetros por rede que pontos efetivos de treino, reavaliando a cobertura após exclusões. Usar lotes, Adam, sementes explícitas e conjuntos disjuntos de treino, validação e teste. Estratificar junto ao alvo, no interior e nos limites, com diagnóstico da fração de sucessores terminais. Nunca treinar com rótulos da solução em malha.

### 6.2. Escolha da melhoria de política

Na etapa de cálculo, oferecer a caixa **Refinar ações com Gauss–Newton**, desmarcada por padrão. Explicar que a opção aumenta o trabalho de treino e pode piorar o desempenho em malha fechada. O comando online vem sempre do ator. Persistir o booleano `use_gauss_newton` na configuração, RPC, histórico e resultado. Ao mudar a opção, recalcular a prévia e invalidar pesos e diagnósticos da configuração anterior.

Congelar o crítico. Comparar comando atual, comando nominal admissível e, quando disponível, candidato que reduz a distância prevista ao alvo. Manter o atual no empate. Com a opção desligada, usar diretamente a melhor proposta admissível como alvo do ator e seu escore no aquecimento. Pular jacobianos, equações normais e recuo de GN. Com a opção ligada, refinar a mesma proposta inicial conforme abaixo, conservando-a se o refinamento falhar. Registrar quantas melhorias foram efetivamente aceitas.

Para custo quadrático positivo com piso, fatorar $Q=L_Q^T L_Q$, $R=L_R^T L_R$. Com erro e e desvio de comando v, minimizar localmente a norma quadrática do vetor

$$
r(u)=\left[\sqrt{h\epsilon},\,\sqrt{h/2}L_Q e(x),\,\sqrt{h/2}L_Q e(y),\,\sqrt h L_R v,\,{\bf1}_{y\notin A}\exp(s_\theta(y)/2)\right]^T .
$$

Essa norma ao quadrado vale $g+V_\theta(y)$ e preserva a ordenação harmônica. Para tempo mínimo substituir as parcelas do estágio por $\sqrt h$. Para custo geral positivo usar $\sqrt g$ e validar finitude. Evitar inversão de valores saturados, escalando as equações pelo maior expoente quando necessário. Calcular $J=\partial r/\partial u$ em comandos normalizados por sensibilidades do integrador ou diferenças finitas respeitando a caixa. Congelar o indicador apenas na derivada local. Resolver nas coordenadas livres

$$
(J^TJ+\lambda I)d=-J^Tr,\qquad u^+=\Pi_U(u+\alpha d).
$$

Limitar a norma infinita do passo e recuar. Repropagar cada tentativa, reavaliando alvo, domínio e o próprio Q harmônico. Aceitar apenas redução finita além da tolerância. Registrar candidatos, ganho e rejeições. Comparar com os candidatos sem GN, inclusive quando a derivada for nula ou mal condicionada. A fronteira do alvo, ReLUs e saturações limitam a busca local. Não há garantia de mínimo global.

### 6.3. Iteração de política generalizada aproximada

1. Inicializar as redes e fixar amostras de validação. No aquecimento, obter ação melhorada e valor correspondente com os mesmos pesos congelados. Ajustar o crítico ao valor e o ator à ação normalizada por erros quadráticos, sem diferenciar através do alvo.
2. Congelar o ator por B ciclos. Armazenar uma transição por ponto para sua ação. A cada ciclo recalcular o alvo $T^\pi w_{\theta_k}$ com o crítico anterior congelado e fazer uma época de regressão. Invalidar o cache ao mudar ator, modelo, passo ou amostras.
3. Congelar o novo crítico. Melhorar as ações como em 6.2 e ajustar o ator aos comandos com uma época. Repetir até o orçamento ou parada declarada. Medir separadamente qualidade do professor e perda na passagem ao ator.
4. Simular somente com o ator e retenção de ordem zero. Nenhuma busca ou rede auxiliar para obter o comando online. Na simulação livre, parar no alvo por padrão. No teste automático obrigatório, continuar com o mesmo ator conforme a seção 6.6.

Perfil experimental inicial com 3.072 pontos de treino, 512 de validação, 64 atualizações do crítico, oito de aquecimento e B=8. São 15 melhorias e 15 épocas do ator. Comparar B=1, B=8, com e sem GN e passo reduzido na avaliação do perfil inicial. Expor orçamento simples e semente, guardar a configuração completa. Proibir seleção de pesos pelas trajetórias de teste.

### 6.4. O que se pode concluir

Como $\partial_w H_g=[1+g(1-w)]^{-2}\le1$, composição com transição fixa e mínimo exato preservam não expansividade na norma uniforme. Mesmo com piso de custo positivo a derivada vale 1 em w=1. Uma contração uniforme exige hipóteses adicionais, por exemplo domínio invariante com $w\le1-\delta$ e $g\ge g_0>0$, dando fator $(1+g_0\delta)^{-2}$. A regressão neural, a minimização local dependente da inicialização e a aproximação do ator podem ampliar erros. Estabilização da perda não certifica otimalidade, estabilidade ou alcance.

Monitorar em sondas inéditas e fixas RMS e máximo de $T^\pi w-w$, defeito frente à busca local, diferença de Q entre ator e professor, RMSE de ação, saturação, mudança dos pesos ou saídas, viabilidade e fração de chegadas. Parar por orçamento, cancelamento, falha ou estabilização empírica com janela e tolerâncias documentadas. Mostrar “aproximação” mesmo em estabilização. Registrar primeiro contato, permanência, violações, custo, tempo de treino e latência por decisão separadamente. Resultados com divergência devem exibir aviso explícito.

### 6.5. Entrega, evidência e aceite

Prévia com amostras, parâmetros, lotes, avaliações de dinâmica, custo de diferenças finitas, cache, otimizador, cópias e pico estimado. Respeitar o orçamento da seção 5 com margem e perfil móvel. Worker Pyodide com NumPy/SciPy, progresso e cancelamento entre lotes, sem produto cartesiano de estados ou ações. Salvar versão, pesos finitos, escalas, configuração, sementes, modelo, revisão e histórico resumido. Reabrir e repetir o comando sem retreinar. Invalidar resultados obsoletos. Substituir mapas nodais por curvas de treino, sondas e trajetórias com limites e unidades.

F9 deve fixar tolerâncias antes da implementação, conferir GN contra diferenças e busca densa em baixa dimensão, testar 5/6/12/20/21 estados, custos constante e variável, caixa assimétrica, alvo e saída, ausência de candidato, falha de memória, cancelamento e reabertura. Executar em navegador real casos lineares e não lineares, incluindo falhas conhecidas, com sementes pareadas e métricas por semente. Manter exemplos autocontidos no ControlLab. Comparar com e sem refinamento, registrando violações após o primeiro contato. Uma redução no custo de um passo não garante segurança em malha fechada.

### 6.6. Diagnóstico obrigatório em malha fechada

Para ambos os modos, executar automaticamente uma bateria de simulações após o treino, antes de apresentar a avaliação da política. Incluir sua duração estimada no orçamento e mostrar progresso e cancelamento. Fixar antes do ajuste as condições iniciais inéditas, a semente, o prazo para chegar e uma janela positiva de observação após o contato. Oferecer valores iniciais editáveis e registrar os efetivamente usados. Usar múltiplas partidas admissíveis fora do alvo, incluindo condições próximas e afastadas quando possível. Não selecionar pesos com essa bateria. Para comparar configurações, reutilizar as mesmas partidas, horizontes, sementes e tolerâncias.

Simular no modelo declarado com a integração de verificação, comando retido e somente o ator. Registrar o primeiro contato e encerrar ali a acumulação do custo do problema. Continuar a trajetória pelo intervalo pós-contato, sem mudar a lei. Interromper em saída do domínio, comando inválido ou falha numérica. Distinguir esses eventos do fim do prazo sem chegada. Uma saída do alvo com retorno dentro do domínio deve aparecer separadamente de divergência.

Exibir por partida e no resumo, com denominadores explícitos e resultados por semente quando houver várias:

- chegada, tempo e custo até o primeiro contato, identificando estatísticas condicionadas à chegada;
- conclusão da janela, permanência ininterrupta, tempo fora, saídas, retornos e presença no alvo ao final;
- violações de limites, máximo afastamento do alvo, falhas e motivo de parada, com acesso às curvas de estados e ações.

Distinguir **pendente**, **incompleto**, **concluído com ocorrências** e **concluído sem ocorrências**. Uma partida encerrada por violação é evidência de falha da política e entra na contagem. Bateria ausente, cancelada ou interrompida por erro de infraestrutura não pode receber selo de conclusão. Manter os resultados parciais visíveis com aviso e permitir repetir os testes sem retreinar. Mudar só as condições de teste invalida apenas o diagnóstico. Persistir a associação entre pesos, modelo, configuração e bateria. A conclusão é empírica e não certifica estabilidade.

**Aceite F9.** Testar no navegador as duas posições do seletor, o padrão desligado, a persistência e a invalidação. Instrumentar a execução para confirmar zero refinamentos GN no modo desligado e zero buscas online nos dois modos. Verificar a bateria automática inclusive com resíduo pequeno e política divergente, saída seguida de retorno, ausência de chegada, cancelamento e reabertura. Conferir que o custo de chegada independe da duração da janela posterior. A falta do diagnóstico obrigatório impede o aceite da entrega.

## 7. Fase 6 · Arquiteturas editáveis no modo sem malha

**Escopo.** Só em “Sem malha · aproximação por ator e crítico”, para 6 a 20 estados. A malha de 1 a 5 estados não apresenta o painel nem muda seu contrato. Ator e crítico têm, independentemente, de uma a três camadas ocultas densas, com 1 a 128 nós inteiros por camada e ReLU fixa. A topologia padrão é `[32, 32]` em cada rede, inclusive ao carregar um projeto anterior sem esses campos. Não alterar a busca de ações, a regra de custo ou a bateria obrigatória como parte do editor.

**Diagrama e contagem.** Mostrar a entrada normalizada de dimensão n, a sequência ordenada de camadas ocultas e a camada afim de saída treinável. Indicar pesos e vieses como treináveis; normalização, dimensões de entrada/saída, ativações e transformações de saída são fixas no treino. O ator tem m saídas e converte logits por tanh e escala afim dos limites de cada atuador. O crítico tem uma saída sigmoidal na representação harmônica; a máscara de alvo impõe valor zero. Para dimensões adjacentes a e b, contar (a+1)b parâmetros em cada transformação afim e somar por rede. Renderizar o esquema legível em celular sem desenhar centenas de unidades. Não representar tanh, sigmoid ou escala física como parâmetros treináveis.

**Contrato e orçamento.** Expor `actor_hidden_layers` e `critic_hidden_layers` como listas ordenadas independentes. A prévia de recursos e o motor usam as mesmas dimensões. Recusar perfis com parâmetros iguais ou acima dos pontos efetivos da respectiva regressão (verificar novamente após exclusões), ou que excedam o orçamento, antes da alocação pertinente. Projetos anteriores continuam abrindo com o perfil padrão. Validar dimensões e pesos antes de reusar o modelo treinado. Mudar qualquer largura invalida pesos e diagnósticos associados; mudar somente a bateria não demanda retreino. Preservar topologias no arquivo `.ctrlab`, incluindo configuração sem pesos, e ao repetir a execução.

**Aceite independente.** Verificar contagens manualmente em topologias distintas, inclusive sem simetria entre as redes; exercitar limites 5, 6, 20 e 21 estados, arranjos inválidos, orçamento, compatibilidade e arquivo com pesos. Confirmar no navegador a arquitetura realmente treinada, a invalidação, reabertura e a bateria em malha fechada. Comparar a referência antiga sem alterar limites ou tolerâncias. O integrador sextuplo é um diagnóstico de controle, não um teste que exige sucesso da configuração padrão; não inferir estabilidade nem confundir alteração de largura com correção do professor guloso.

## 8. Fase 7 · Seleção da ação no modo sem malha

Preservar a divisão dimensional: malha em 1–5D e opção experimental sem malha em 6–20D. A escolha aplica-se à **ação efetivamente usada em malha fechada**, não muda o treino de ator e crítico. No ensaio sem malha, permitir alternar a regra depois do treino ou da importação de pesos e repetir a mesma bateria. A escolha padrão e o significado de projetos anteriores são **MLP (ator)**. Esta seção estende a regra de execução da Fase 5 apenas quando o usuário escolhe explicitamente **Enumeração (crítico)**.

Na enumeração, usar produto cartesiano de 3 ou 5 níveis equiespaçados na caixa de comandos, um mesmo número de níveis por entrada, até 81 ações conjuntas. Isso não cria malha de estados nem tabela de decisões. Para cada comando prever um passo com o modelo e o mesmo RK4 (duração e subpassos) da bateria. Descartar transições inválidas e minimizar o custo harmônico transportado, usando valor zero se o sucessor está no alvo. O desempate privilegia menor distância normalizada ao comando nominal ou ao centro da caixa e depois ordenação lexicográfica. Usar a mesma regra após o primeiro contato, sem acumular novo custo de chegada, sem aplicar refinamento de Gauss–Newton e sem chamar o ator. Se não houver comando admissível, registrar o fim da partida separadamente; não substituir a política. A bateria precisa poder cancelar durante a enumeração.

Persistir a escolha e o tamanho do catálogo na bateria; alterar só a ação em malha fechada invalida o diagnóstico, não a assinatura de síntese nem os pesos. Mostrar cardinalidade explícita e latência por decisão, além da estimativa conservadora de avaliações de dinâmica, que inclui busca e verificação, antes de executar. O custo da busca cresce exponencialmente com o número de entradas, e a política do ator dispensa essa busca online. Um catálogo mais denso pode reduzir o melhor escore de um passo quando contém o catálogo anterior, mas isso não garante melhor desempenho da política aproximada ao longo da trajetória.

A F9 deve testar um caso analítico cuja ação ótima em um passo seja conhecida, transição sem candidato, ingresso no alvo, o que ocorre depois do contato, arquivo legado e novo, troca de regra sem recálculo dos pesos, limites de dimensão e de orçamento, e publicar sem alterar a versão estável.


## 9. Fase 8 · Alvo automático por ponto e LQR local

Extensão planejada para os dois motores. Preservar a caixa e o comportamento dos arquivos antigos. Ao escolher **Ponto com estabilização local**, o usuário informa apenas o estado desejado no bloco de alvo. Exibir o equilíbrio, a entrada calculada, pesos, ganho, região, método de verificação e eventuais recusas. Calcular tudo no Worker. Manter a divisão entre malha (1–5) e aproximação (6–20).

### 9.1. Equilíbrio e regulador

Resolver $f(x_*,u_*)=0$ na caixa de comandos, com critério determinístico de proximidade ao nominal entre soluções encontradas. Conferir resíduo escalonado, finitude, margens e equilíbrio no mapa integrado. Se não encontrar solução válida, explicar a falha, sem deslocar o ponto. Para referências declaradas constantes, projetar no espaço do erro físico. Manter a referência fixa por trecho e recalcular após mudança. Um ganho comum para toda uma família exige verificação sobre a família. Recusar modos não estabilizáveis no erro.

Linearizar a transição sob retenção no período efetivo da lei. Com $e=x-x_*$ e $v=u-u_*$, escrever $e^+=Ae+Bv$ localmente. Reutilizar Q e R compatíveis do custo quadrático. Para tempo mínimo e demais casos escolher diagonais positivas pelo inverso do quadrado das escalas físicas. Validar detectabilidade, condicionamento, compatibilidade de centros e definitude. Não modificar o custo externo silenciosamente. Para a quadratura trapezoidal usar

$$
\begin{bmatrix}Q_d&S\\S^T&R_d\end{bmatrix}
=\frac h2\left[\mathrm{diag}(Q,2R)+[A\ B]^TQ[A\ B]\right].
$$

Resolver a Riccati discreta com termo cruzado S. Obter $K=(R_d+B^TPB)^{-1}(B^TPA+S^T)$ por solução linear. Conferir resíduo, $P\succ0$ e raio espectral de $A-BK$ menor que um.

### 9.2. Construção e verificação

Definir $W=e^TPe$ e alvo $W\le\rho$. Para cada face de estado e comando escrita como $a^Te\le b$ após substituir $v=-Ke$, limitar $\rho\le b^2/(a^TP^{-1}a)$ com margem positiva. Tratar faces nulas, limites assimétricos e equilíbrios na fronteira. Começar abaixo do mínimo com margem documentada e reduzir o raio se necessário. Nunca pressupor que saturar o comando mantém a prova.

Verificar com a dinâmica não linear, em borda e interior, restrições nos estágios, comando mantido e decréscimo $W(e^+)-W(e)\le-\alpha\|e\|^2$ para algum $\alpha>0$. Usar sondas reproduzíveis e busca do pior caso. Registrar o pior ponto, raio, passo, integrador e margens. Distinguir invariância nos instantes de comando de segurança entre amostras. Rotular amostragem como **verificação numérica**, reservando “certificado” para demonstração válida sobre todo o conjunto. Se falhar, reduzir o raio ou recusar o modo com diagnóstico. Conferir resolução do alvo na malha e nas amostras e exigir refinamento ou recusa se insuficiente. Não inflar o alvo para passar nos testes.

### 9.3. Síntese e execução

Fora do alvo aplicar o seletor previsto para cada motor. Dentro aplicar $u_*-Ke$ desde o primeiro instante admissível, inclusive partida interna. Reavaliar a pertinência em cada amostra e retomar a lei externa se sair. Registrar cada troca. Esta opção explícita estende as regras anteriores de continuidade da política. Preservar também a execução sem troca para comparação.

Por padrão, valor terminal zero para primeiro contato. Como opção avançada no quadrático compatível, usar $W/(1+W)$ na fronteira e no interior, inclusive nos sucessores, antes da interpolação e na regressão. O piso temporal só incide até contato. O custo terminal altera o problema. Para interpretar W como cota do custo quadrático restante exigir $\Delta W\le-g_{\rm quad}$ em toda a região com a lei local. A Riccati linear isolada não demonstra essa desigualdade na planta não linear.

Separar chegada, prazo vencido, custo externo, parcela terminal e violações anteriores do diagnóstico posterior de permanência, reentradas, violações e convergência ao ponto. Avaliar pares com o mesmo alvo e pesos com e sem troca. A troca isolada deve preservar a trajetória até o contato. Persistir configuração e evidências, invalidando ao mudar planta, referência, limites ou discretização.

## 10. Fase 9 · GPI com diferenciação reversa própria

Opção experimental para 6–20 estados após a Fase 8. Preservar métodos anteriores, inclusive enumeração para diagnóstico. Implementar em NumPy no Worker, com a gramática segura existente. A opção de treino direto dispensa GN e catálogo de rótulos. Desabilitar esses controles de treino incompatíveis. O ator atua sozinho no exterior quando selecionado, com LQR interno apenas se solicitado.

### 10.1. Atualizações

Iniciar com 40 épocas do crítico e 80 do ator como perfil de ensaio, B=1 e alternativa B=5. Para cada bloco, congelar o ator e armazenar as transições de um passo das origens externas. Recalcular em cada época o alvo harmônico com o crítico anterior congelado, ajustando o crítico por erro quadrático. Congelar depois o crítico por 2B épocas e minimizar diretamente a média de $H_g(w)$ da seção 6.1, sem diferenciar pelo ajuste do crítico. Invalidar o cache ao mudar o ator. Registrar sementes, lotes, cobertura, parâmetros, custo e número de avaliações. Estratificar também fora da elipsoide quando aplicável.

Com $y=F_h(x,u)$, $w=\bar V(y)$ e $D=1+g(1-w)$, propagar o adjunto

$$
\nabla_u H_g=D^{-2}\left[(\partial_u F_h)^T \nabla_y w+(1-w)^2\nabla_u g\right].
$$

Incluir em g as duas pontas do trapézio e a dependência indireta pelo sucessor. Na região terminal usar gradiente zero para valor nulo ou $2Pe/(1+W)^2$ para a extensão quadrática. Diferenciar o ramo ativo. Tratar a fronteira de contato como não suave. Registrar ações inválidas com sentinela 1 e gradiente local zero, monitorando pontos sem sinal de correção. Aplicar a cadeia ao mapa físico, tanh e pesos do ator. Não interpretar redução do escore como garantia de chegada.

### 10.2. Motor e aceite

Implementar fita de operações da árvore validada e produtos vetor-jacobiano para todas as primitivas suportadas, com acumulação em símbolos repetidos e regras explícitas em pontos não suaves. Recusar operações sem derivada suportada com mensagem localizada. Retropropagar nos subpassos em ordem inversa e nos quatro estágios RK4 de k4 até k1, acumulando a contribuição de cada uso do comando retido. Evitar jacobiano completo por amostra. Orçar ativações, fita, cópias e lotes antes de executar. Preservar cancelamento e diagnóstico obrigatório.

F9 deve comparar contra derivadas analíticas, diferenças centrais fora de quinas e biblioteca independente somente nos testes offline. Cobrir composição não linear, custo variável, escala, múltiplos subpassos, ambos os contornos e modos inválidos. Medir tempo e memória em 6/12/20 estados com 2/4/8 entradas e paridade no navegador. Em malha fechada comparar sementes pareadas, política fixa, frequências de alternância, método anterior e enumeração onde viável. Fixar limiares antes de medir. Exigir resultados por semente e separar treinamento da ação externa da estabilização local. Manter o modo optativo até avaliação independente.


## 11. Fase 10 · VI harmônica e perda configurável do ator

Após aceite da F9, **VI com crítico congelado e refinamento D16** será a sugestão inicial para novos treinos com ator MLP sem malha (6–20 estados). Esta seção prevalece sobre padrões de treino anteriores. Preservar GPI e a escolha independente de execução por enumeração ou MLP. Manter a malha de 1–5 estados e os modos legados. Projetos anteriores abrem com o método original e só migram por escolha explícita. A condição terminal segue a seção 9. O horizonte de treino não muda o problema de horizonte infinito.

### 11.1. Sequência de cálculo

1. Ajustar o crítico por iteração de valor (VI). Congelar a rede anterior durante cada regressão para o mínimo aproximado de $\bar Q(x,u)=H(g(x,u),\bar V(F(x,u)))$, com $H(s,w)=1-(1-w)/(1+s(1-w))$. Usar RK4 com retenção, custo trapezoidal e limites físicos. Resolver a busca sem consultar o ator. Referência contínua em comandos normalizados começa no nominal, testa extremos por coordenada e refina com gradiente projetado e busca de passo incluindo zero. Manter Gauss–Newton opcional, desligado por padrão. Registrar orçamento, desempate determinístico, validação inédita e parada por tolerância ou limite. A regressão neural não herda garantia de contração.
2. Congelar os parâmetros finais e recalcular comandos gulosos $u_g$ e escores com esse crítico. Excluir e contar pontos sem sucessor admissível na supervisão. Falhar explicitamente se faltar suporte. O gradiente em relação ao estado continua disponível.
3. Pré-treinar o ator limitado por tanh, depois refiná-lo mantendo o estado do Adam. Somente o ator muda. Na execução MLP externa basta uma avaliação determinística, sem busca, ruído ou otimização de horizonte. Dentro do alvo aplicar a estratégia terminal configurada.

### 11.2. Composição da perda

Cada etapa minimiza $\sum_i a_i L_i$ com pesos absolutos independentes. Médias em lote, ações em coordenadas normalizadas e retornos harmônicos. Não renormalizar a soma ao alterar uma caixa.

| Termo selecionável | Definição | Pré-treino D16 | Refinamento D16 |
|---|---|---:|---:|
| Regressão R | Média dos erros quadráticos por componente entre ator e $u_g$ | 1 | 1 |
| Bellman B | Média de $[\bar Q(x,\pi(x))-\bar Q(x,u_g)]_+$, derivada zero no empate | λ/2 | λ/2 |
| Gradiente determinístico C | Média de $\bar Q(x,\pi(x))$ nos estados visitados ativos, cortando a derivada da distribuição dos estados | 0 | 0 |
| Retropropagação no tempo D | Média do retorno $J_N$ diferenciado através da trajetória | 0 | λ/2 |
| REINFORCE E | Estimador por razão de verossimilhança do retorno estocástico | 0 | 0 |

Sugerir λ=1 para tempo mínimo e λ=100 para quadrático com tempo, portanto **0,5 ou 50** para cada termo de retorno ao ativá-lo. São pontos de partida do VANT normalizado. Para custo personalizado iniciar com λ=1 e sinalizar a necessidade de verificar escalas. Os pesos da perda não alteram Q, R ou o termo temporal do problema físico. B mede a perda frente ao professor aproximado. C coincide com o gradiente do resíduo assinado em estados fixos, mas não com B nem com o resíduo ao quadrado.

Para D e E usar $S_t=\sum_{j<t}g_j$ e $J_N=H(S_\tau,w_\tau)$ até o primeiro contato, violação ou horizonte N. Usar crítico na truncagem, contorno harmônico configurado no contato e retorno 1 na violação. D propaga adjuntos pela fita da Fase 9, incluindo dependência do comando no estado e parâmetros compartilhados. Aplicar $\partial_s H=(1-w)^2/[1+s(1-w)]^2$ e $\partial_w H=1/[1+s(1-w)]^2$. Diferenciar o ramo ativo, sem derivar comparações. Contar saturação e gradiente nulo.

Para E, amostrar $z_t=\mu_\theta(x_t)+\sigma\xi_t$ antes da tanh com ruído normal padrão. Usar a média por trajetória da soma temporal de $(J_N-H(S_t,\bar V(x_t)))\log p_\theta(z_t|x_t)$, destacando do grafo a vantagem, os estados e a amostra z. Diferenciar apenas a log-densidade com a amostra fixa. Registrar retorno separado dessa perda auxiliar. Fluxo aleatório independente e reprodutível. Em F somar D determinístico e E estocástico.

### 11.3. Painel e rastreabilidade

Mostrar D16 pronto para uso. Em **Personalizar perda do ator**, oferecer por etapa caixas, pesos, descrição e fórmula efetiva, opção de omitir etapa, restaurar sugestões e salvar combinação personalizada. Peso zero desativa cálculo e consumo correspondente. Exigir ao menos uma etapa e um termo positivo por etapa ativa, pesos finitos não negativos, horizonte inteiro positivo para C/D/E (16 inicialmente) e σ positivo finito para E (0,12 inicialmente). Aceitar vírgula decimal. Revalidar no núcleo. Preservar edições manuais ao mudar custo e oferecer reaplicação das sugestões. Bloquear combinações sem suporte ou orçamento explicando o motivo.

Atalhos de reprodução com R de peso 1 e demais termos ativos de peso λ/2. A usa R nas duas etapas, B usa R+B, C usa R seguido de R+C. Os demais partem de R+B e mantêm ambos, acrescentando C em C+, D em D2/4/8/16, E em E ou D e E em F. Expor horizonte e orçamento em opções avançadas. Referência experimental de 160 iterações VI, 80 épocas iniciais e 100 atualizações de refinamento com lotes de 128, sujeita à estimativa prévia de recursos. Não reduzir silenciosamente o horizonte.

Persistir versão, etapas, termos, pesos efetivos, horizonte, σ, sementes, orçamentos e motivo de parada no contrato, RPC, projeto e exportação. Exibir históricos brutos e ponderados, normas de gradiente por termo, tempo e memória. Permitir repetir só o ajuste do ator com crítico compatível, invalidando resultados obsoletos. Exigir diagnóstico em malha fechada após cada alteração antes de qualificar a política.

### 11.4. Evidência e aceite

No ensaio VANT 6D de 16 sementes, B e D16 atingiram respectivamente 1160 e 1230 permanências em 1384 partidas de tempo mínimo, 1306 e 1382 no quadrático com tempo. F obteve 1280 e 1362. O LQR local participou da permanência. São referências experimentais, sem garantia de transferência ou limiar automático de aceite.

F9 deve pré-fixar tolerâncias, comparar sementes e partidas pareadas sem escolher épocas pelo teste, separar entrada, permanência, saídas, violações, custo nos sucessos comuns e latência. Comparar gulosa, GPI, A–F e ablações de pesos. Verificar crítico imutável, derivadas direcionais fora das quinas, estimador E em expectativa, cancelamento, orçamento em 6/12/20D, paridade CPython/Pyodide, persistência antiga e nova e regressão da malha. Publicar limites e resultados por semente antes de promover o padrão.

## 12. Fase 11 · Manutenção da prévia 2.0

Abrir depois do aceite formal de `WP-V2-P10-11-F9-CLOSE`. A referência é a árvore de código da prévia aprovada no fechamento da Fase 10, identificada pelo SHA de aceite e pelo manifesto publicado. Não trabalhar em `stable` nem usar essa linha como referência para comparar resultados. A abertura não autoriza publicar por si só.

### 12.1. Inventário antes da mudança

A F9 registra, no handoff de `WP-V2-P11-01-F9-BASELINE`, a árvore, ambiente, versões, comandos e resultados da bateria anterior. Para cada candidato, indicar arquivos e chamadores, semântica em comum, risco, teste que cobre a mudança e redução verificável (por exemplo, eliminar duas implementações independentes do mesmo contrato). Código descrito como morto exige evidência de ausência de chamadores, inclusive despacho dinâmico e importações. Escolher poucos recortes independentes; se não houver ganho demonstrável, registrar **sem alteração** no pacote, com justificativa e sem mudança estética.

Usar as mesmas configurações, arquivos, sementes, condições iniciais e perfis da referência e do candidato, com versões fixadas. Registrar tempo de ponta a ponta e pico de memória por perfil, ambiente e amostra, separando ruído de medição de regressão. Congelar a regra de comparação antes de alterar código. Não afrouxar tolerâncias, remover testes ou trocar oráculos para passar.

### 12.2. Frentes e invariantes

- **F1:** reduzir duplicações de validação, despacho e persistência só onde o contrato coincide. Manter envelopes, códigos de erro, chaves, versões, formatos, roundtrip de `.ctrlab`, política de recálculo e identidades de síntese, diagnóstico e crítico. Comparar snapshots novos, legados e somente configuração; não migrar destrutivamente.
- **F6:** separar responsabilidades e extrair implementações compartilhadas quando a semântica for a mesma. Não fundir trapézio e RK4, contorno e custo, nem buscas diferentes por semelhança superficial. Preservar fórmulas, pesos, políticas, tolerâncias, limites, ordem de desempate, sementes e critérios de parada. Para os mesmos ensaios, comparar etapas, contagens, violação, ações, custo, entrada e permanência; diferenças numéricas devem permanecer dentro das tolerâncias já aprovadas.
- **F7:** consolidar rotas, tipos ou validações duplicadas sem alterar conteúdo das mensagens, progresso, cancelamento, persistência ou proteção contra resultado obsoleto. Verificar malha e sem malha, restauro de sessão, orçamento e cancelamento real no Worker.
- **F8:** simplificar componentes e conexões da tela sem alterar interface pública, controles, textos, valores iniciais ou sequência de uso. Testar as jornadas existentes em 390 e 1180 px, navegação por teclado, estados vazios, erros, progresso e cancelamento. Não refazer manuais por estética.

O escopo abrange caixa manual, LQR terminal, malha, GPI legada e direta, VI/D16 e seleção por enumeração, quando tocados. Não acrescentar modos, alterar o custo físico ou promover a maturidade de resultados. Outros achados ficam no inventário, fora desta rodada.

### 12.3. Gates e fechamento

Antes de rodar os **dois comandos de fechamento históricos, preservados integralmente** em `WP-V2-P09-09-F9-CLOSE` e `WP-V2-P10-11-F9-CLOSE`, instalar as dependências fixadas e os binários reais de Chromium e Firefox conforme a CI (`scripts/requirements-browser.lock` e `python -m playwright install --with-deps chromium firefox`), conferir Node e o artefato local servido sob `/preview/`, e verificar bootstrap do Worker/Pyodide e uma resposta RPC real em cada navegador. Executar as jornadas aplicáveis nos dois navegadores com o seletor `CONTROLLAB_BROWSER`, registrando versão, resultados, skips e motivo. Ausência de navegador, build, Worker ou cenário obrigatório bloqueia o aceite; não substituir por mock. O comando consolidado dos pacotes F9 não substitui o registro dos dois comandos históricos.

Antes do push do candidato, repetir também o fluxo do campo de observação em 390 e 1180 px (tests/e2e/test_optimal_control_e2e.py) e a amostragem RSS/PSS dos dois perfis 5D (tests/performance/test_optimal_control_budget.py, Linux/Chromium). Usar versões, comando e teto da CI, com pelo menos três amostras em execução. Rodar os casos afetados de síntese e análise MIMO se um recorte científico tocar código compartilhado.

A F9 confirma escopo, equivalência, regressão CPython/Wasm/E2E, recursos e CI A–G e verifica o manifesto e a jornada da prévia publicada, mantendo o hash estável intacto. Revisa README, índice, Wiki, manuais e PDF apenas para corrigir impacto real; se a experiência permaneceu igual, registra por que a documentação não precisou mudar. Nenhum pacote nasce aceito.

## 13. Fase 12 · VI harmônica + refinamento do ator

Cadeia aditiva a partir do aceite formal de `WP-V2-P10-11-F9-CLOSE`. Não incorpora candidatos de manutenção pendentes, não dispensa o bloqueio da linha de base da Fase 11 e não altera `stable`. Somente o método `harmonic_vi` sem malha recebe a nova jornada. Preservar os demais métodos, a operação combinada já publicada, os presets e os arquivos anteriores.

### 13.1. Treinar em duas etapas

1. **Treinar crítico (VI harmônica).** Preparar e executar só os controles de problema, arquitetura do crítico e orçamento da VI. Não exigir configuração de ator, executar atualização de ator ou emitir pesos fictícios de ator. Expor histórico e motivo de parada da VI, orçamento e identidade do crítico. Antes de concluir o ensaio, conservar o crítico somente na sessão ativa, sem criar política, diagnóstico de malha fechada ou arquivo de pesos isolado.
2. **Treinar/refinar ator.** Selecionar um crítico compatível já disponível e configurar arquitetura, etapas e perda do ator separadamente. Validar ação, modelo, discretização, alvo geométrico e terminal, parâmetros da VI e identidade e integridade dos pesos. Recalcular o professor com o crítico preparado, sem repetir VI ou modificar seus pesos. Executar as etapas ativas da perda e a bateria de malha fechada do ator; guardar histórico, motivos de parada, identidades e evidência. Alterar só as opções do ator ou da bateria não invalida o crítico compatível; alterar uma entrada científica da VI invalida a associação. Um crítico incompleto, cancelado ou incompatível não habilita a etapa.

Cada etapa tem preparação, estimativa conservadora, execução, progresso e cancelamento próprios, com os limites existentes. A persistência em .ctrlab refere-se ao ensaio completo. Não usar a falta de ator na primeira etapa como exceção aos tetos. Distinguir um crítico parcial de um pronto para o ator. Ao restaurar projetos, não inventar pesos do ator nem reexecutar treino implicitamente. Limitar a qualificação em malha fechada à política e à bateria efetivamente executadas.

### 13.2. Nomes dos atalhos

Exibir **VI harmônica + refinamento do ator**. Apresentar nome descritivo junto do ID existente, mantendo a fórmula, o código persistido e as sugestões dependentes do custo. Onde as etapas diferem, explicitar pré-treino → refinamento:

| ID preservado | Termos exibidos |
|---|---|
| A | Regressão (R) |
| B | Regressão + Bellman (R+B) |
| C | Regressão → regressão + gradiente determinístico (R → R+C) |
| C+ | Regressão + Bellman → acrescentar gradiente determinístico (R+B → R+B+C) |
| D2, D4, D8, D16 | Regressão + Bellman → acrescentar retropropagação no tempo (R+B → R+B+D; horizonte 2, 4, 8, 16) |
| E | Regressão + Bellman → acrescentar REINFORCE (R+B → R+B+E) |
| F | Regressão + Bellman → acrescentar retropropagação no tempo e REINFORCE (R+B → R+B+D+E) |

### 13.3. Aceite independente

F9 fixa comparação com sementes e orçamentos pareados antes da implementação. Comprovar que o modo só-crítico não instancia, treina nem executa um ator; a identidade dos pesos do crítico é a mesma antes e depois da segunda etapa; e o resultado separado preserva a semântica do caminho combinado para os mesmos parâmetros. Incluir reabertura do .ctrlab de um ensaio completo, preservação do crítico na sessão antes do ajuste do ator, reabertura de arquivo legado, alteração só na perda do ator, recusa de crítico obsoleto ou adulterado, cancelamento em cada etapa, ausência de diagnóstico fictício e execução da bateria quando há política.

Os comandos de aceite do PROJECT_STATE apontam para as suítes de oráculos, F1, F6, F7/F8, Wasm e navegador. Os casos de separação das etapas também são exercitados no RPC, Worker e em `tests/e2e/test_actor_loss_close.py`. Manter gates, tolerâncias, tetos e comandos históricos. No fechamento, repetir a bateria real em Chromium/Firefox com Worker Pyodide e confirmar CI A–G, manifesto e jornada sob a prévia publicada, além de revisar documentação afetada. Nenhuma mudança de fórmula decorre desta organização em etapas.

## 14. Fase 13 · Migração do motor de controle ótimo para Rust/WASM

O [plano de migração](ControlLab_Web_2.0_Migracao_Rust_WASM.md) define os onze pacotes de implementação e qualificação nas cinco etapas. Escopo restrito a esta bancada. Preservar a formulação harmônica, os integradores de cada método, a seleção de política, os contratos de projeto e a separação entre crítico e ator. Python continua como referência executável e caminho de recuperação. Os testes experimentais orientam o porte. A ativação depende de paridade científica, segurança, recursos, medições no Worker e aceite F9 por perfil. A abertura da fase mantém os motores atuais e os limites vigentes.
