# Controle ótimo na prévia 2.0

**Aba 8 · Roteiro prático | Beta para estudo e demonstração**

Este suplemento acompanha a [prévia 2.0](https://kozttah.github.io/ControlLab_Web/preview/) do ControlLab Web. As bancadas da versão estável 1.x continuam no manual de uso próprio.

## 1. Tempo mínimo com um integrador

Na aba **Controle Ótimo**, escolha **Integrador 1D · tempo mínimo** na **Galeria de exemplos** e clique em **Carregar exemplo**.

- Estado x entre −1 e 1 m, ação u entre −1 e 1 m/s e dinâmica **ẋ = u**. O alvo é x = 0. A malha tem **17 nós** e o catálogo tem três ações: −1, 0 e 1.
- **Passo da síntese Δt (s): 0,125**. Deixe **Custo ℓ(x,u)** vazio: o motor usa ℓ = 1, de modo que o custo acumulado mede o tempo.
- Use **Verificar configuração** para conferir a grade e a estimativa de recursos. Em seguida, escolha **Calcular política**. O integrador é um caso em que se pode conferir o resultado à mão.

De x₀ = 0,5 m, o menor tempo até zero é **J = 0,5 s**, com u = −1 m/s enquanto a ação é aplicada. O valor armazenado pela transformação harmônica é **V̄ = J/(1 + J) = 1/3**. O valor é o mesmo nas duas observações abaixo.


**Motor de cálculo.** `Automático` escolhe por operação e perfil. `Rust/WASM` explícito não troca silenciosamente para Python. Leia o motor solicitado e o efetivo separadamente para síntese, treino e simulação. Um resultado híbrido pode usar Python para escolher uma ação e Rust para integrar a trajetória. Mudar a seleção depois da síntese não reescreve o histórico do cálculo salvo. Consulte a [auditoria por perfil](../audits/FASE_13_COV15_RUST.md): o ganho depende do problema.

## 2. Duas simulações, a mesma política

Em **Resultados e simulação**, confirme **Condição inicial · x = 0,5** e deixe **Subpasso de integração (s, opcional)** vazio. Em **Tempo máximo de observação (s)**, use os dois valores da tabela, clicando em **Simular em malha fechada** após cada alteração. Não recalcule a política entre os ensaios.

| Tempo máximo | Parada exibida | Tempo e estado finais |
| --- | --- | --- |
| 0,25 s | Fim do tempo de observação | t = 0,25 s; x = 0,25 m |
| 0,75 s | Alvo atingido | t = 0,5 s; x = 0 m |

A síntese resolve uma aproximação **estacionária** da equação de Hamilton–Jacobi–Bellman (HJB) para horizonte infinito, com alvo absorvente. O tempo acima só limita a observação; não cria um problema de horizonte finito. Na simulação, o motor escolhe a melhor ação do catálogo usando o valor calculado e mantém o comando entre amostras. Confira nos gráficos os estados e a ação em patamares. O pontilhado de cada estado indica seu intervalo-alvo (uma linha para alvo pontual). Para chegar ao alvo, todos os estados devem estar simultaneamente em seus intervalos. A grade leve e a marca no meio de cada eixo ajudam na leitura.

---

## 3. Malha, custo e diagnósticos

- **Custo e dinâmica.** Use uma derivada por estado. Para um custo próprio, use ℓ(x,u) finito e estritamente positivo fora do alvo, Lipschitz em x e u e convexo em u. A inspeção numérica de um custo livre não certifica essas hipóteses. Dinâmica afim nas ações é o perfil analítico de referência; a bancada sinaliza quando a expressão não é afim. A ação escolhida vem do catálogo discreto, não de uma busca contínua.
- **Alvo e passo.** O alvo é uma caixa fechada e precisa conter ao menos um nó. A síntese usa o trapézio implícito na dinâmica e a quadratura trapezoidal no custo, com ação constante no passo. Se um sucessor sai do domínio, a ação é inadmissível naquele cálculo; o motor não recorta o estado nem extrapola. Reduzir Δt ou ajustar malha e alvo pode mudar a aproximação, especialmente perto da borda. A observação usa integração separada com subpassos e pode parar antes do tempo pedido.
- **Como ler os resultados.** A média nodal de V̄ ao longo das iterações mostra a evolução do cálculo; confira também o resíduo, a fração de nós saturados e o motivo de parada. Média, resíduo nodal e trajetória nominal não certificam a HJB contínua nem a chegada. V̄(x₀) = 1 impede a simulação inicial; isso não prova que o alvo seja inalcançável no modelo contínuo.

## 4. Experimente a malha adaptativa

Carregue **Sistema acoplado 2D · custo variável**. Comece com **Uniforme** e compare com **Adaptativa (1 a 3 estados)**. Observe as **curvas de nível de V̄** (passos de 0,1), o alvo e, após simular, a trajetória. A opção **Mostrar elementos da malha adaptativa** sobrepõe a triangulação. Para grades maiores, o gráfico é identificado como amostrado, sem alterar a síntese. Compare também o defeito amostrado por nível. O refinamento local usa amostras fora dos nós: o indicador orienta onde refinar, mas não é cota certificada de erro e pode não cair a cada rodada. Por exemplo, um novo nó a menos de um passo da fronteira pode evidenciar uma saída do domínio que a malha grossa não representava. Se a interface oferecer simulação apesar do resultado adaptativo parcial, ela usa a política discreta convergida na última malha calculada.

Em 1D e 3D, o motor subdivide intervalos selecionados nos eixos, formando uma grade não uniforme, em vez de usar a triangulação local de 2D. Em 3D, cada ponto novo no eixo gera um plano de nós: comece com poucos pontos por eixo. **Limite de refinamentos** e **Tolerância do indicador adaptativo** só ficam ativos no modo adaptativo.

## 5. Recursos e arquivo de sessão

O perfil **Móvel (menor)** tem limites menores. O perfil **Desktop** aceita malhas uniformes de até cinco estados, desde que número de nós, ações conjuntas e pares nó–ação também caibam nos limites. Ao receber uma recusa, reduza pontos por eixo ou ações. A memória exibida em **Verificar configuração** estima dados numéricos, não o pico de RAM da página e dos Workers.

Em **Registro no Workspace**, use **Guardar ensaio na sessão** e depois **Salvar .ctrlab** no cabeçalho. **Incluir só a configuração** omite resultados e observação. O arquivo é passivo: **Abrir .ctrlab** restaura a configuração e os dados salvos sem rodar cálculo; use **Calcular política** de novo para simular.

**Referências:** [Campos, Neto e Macharet · transformação harmônica e esquema semi-lagrangiano, §3.1.1 e Apêndice A](https://arxiv.org/html/2403.16859v4#S3.SS1.SSS1) · [Grüne · refinamento adaptativo para a HJB discreta](https://epub.uni-bayreuth.de/id/eprint/5439/).

---

## 6. Modo experimental sem malha

**Fase 5 · roteiro experimental da prévia 2.0.** As seções anteriores continuam valendo para **Malha · 1 a 5 estados**. A opção **Experimental · sem malha, 6 a 20 estados** é explícita e não usa uma grade cartesiana de estados ou de ações. A dimensão é um limite de entrada, não uma promessa de viabilidade, precisão ou velocidade. O modo experimental não altera a linha estável 1.x.

### Comece pela rede térmica não linear de seis estados

1. Na **Galeria de exemplos**, carregue **Rede térmica não linear 6D · aproximação sem malha**. Seis zonas trocam calor em anel por termos lineares e cúbicos; só as zonas 1 e 4 têm atuação direta. As outras quatro só respondem aos comandos pelo acoplamento. Confira a caixa do alvo, o passo de síntese e os limites de estados e comandos. O tempo mínimo usa custo de estágio unitário; se mudar o custo, o acumulado deixa de representar necessariamente segundos. No modelo próprio, o custo deve ser positivo fora do alvo. A checagem de uma expressão livre em amostras não prova positividade ou convexidade globais.
2. Comece com **Refinar ações com Gauss–Newton** desligado. Em **Partidas e janela da bateria obrigatória**, confira a semente, os estados iniciais distintos fora do alvo, o prazo de chegada e a janela positiva depois do contato. Faça a verificação da configuração. A estimativa inclui o treino e a bateria; não é medição de pico de RAM da página ou do Worker. Se o orçamento for recusado, reveja amostras, iterações ou duração dos testes sem sacrificar cobertura silenciosamente.
3. Clique em **Treinar e testar em malha fechada**. A bancada roda a bateria automaticamente, com progresso e cancelamento. Para comparar o efeito de Gauss–Newton, mantenha sementes, amostras, passo, orçamento e partidas iguais, marque a caixa e volte a treinar. A troca da opção invalida os pesos anteriores e o diagnóstico associado. Compare as trajetórias, não só a perda de treino.

[Baixar a configuração do exemplo (.ctrlab)](https://raw.githubusercontent.com/kozttah/ControlLab_Web/main/docs/manual/assets/rede_termica_6d.ctrlab) para abrir direto na bancada.

Compare com comando nulo nas mesmas partidas. No modelo, sem atuação e com observação estendida, as duas partidas com zonas quentes e frias chegam em 1,2 s pela própria troca de calor. As outras quatro levam 4,4 s para todas as zonas entrarem no alvo. O prazo de 3,6 s é só um parâmetro da bateria, não uma condição de treino. O **Teste rápido · 6D dissipativo desacoplado** continua na galeria para verificar a interface, não como demonstração de controle acoplado.

### O que é treinado

O **crítico** aproxima o valor harmônico. Para cada ação considerada durante o treino, a bancada mantém o comando por um passo, integra o estado por RK4 com subpassos e aproxima o custo pela média trapezoidal das taxas do início e do fim. O alvo vale zero; a chegada da síntese é amostrada e cobra o último passo inteiro. Para o custo integrado g e o valor sucessor w, a atualização é (w + g(1 − w))/(1 + g(1 − w)). As metas da regressão usam redes congeladas durante a atualização.

No **GPI legado**, o ator aprende a reproduzir comandos melhorados dentro da caixa. O GPI direto usa outro ajuste, descrito ao fim desta seção. Sem Gauss–Newton, ele aprende com a melhor proposta admissível; com a opção ligada, a bancada tenta refinar essa proposta no treino, descartando refinamentos que não melhorem o escore ou violem as restrições. O refinamento custa avaliações adicionais, pode piorar o desempenho em malha fechada e não garante mínimo global. Na simulação, Gauss–Newton nunca é executado. A opção padrão aplica a saída do ator; a enumeração é uma escolha separada para a bateria.

### Como ler a bateria obrigatória

- **Primeiro contato.** Leia quantas partidas chegaram, o tempo de chegada e o custo acumulado somente até esse instante. As médias de tempo e custo de chegada se referem às partidas que chegaram; confira o denominador.
- **Depois do contato.** A mesma regra de ação continua durante a janela escolhida. Diferencie ficar dentro sem interrupção, sair e voltar dentro do domínio, terminar fora e violar o domínio ou o comando. Confira as curvas de estados e comandos, o máximo afastamento, o tempo fora e o motivo de parada. Uma saída com retorno não é o mesmo que divergência.
- **Estado da bateria.** Um ensaio pode estar pendente, incompleto, concluído com ocorrências ou concluído sem ocorrências. Cancelamento ou falha de infraestrutura não vale como conclusão; falhas da própria política entram na contagem de ocorrências. A janela não adiciona custo ao primeiro contato. Mesmo um diagnóstico concluído sem ocorrências descreve apenas as partidas ensaiadas. Nem esse resultado nem um resíduo pequeno certificam estabilidade, alcance ou otimalidade.

### Retome o ensaio sem retreinar

No **Registro no Workspace**, guarde o ensaio completo e use **Salvar .ctrlab**. Ao reabrir, os pesos salvos permitem repetir os testes sem retreinar. A opção de guardar só a configuração não leva os pesos. Mudar somente a bateria preserva os pesos, mas invalida o diagnóstico anterior; use **Repetir testes sem retreinar**. Mudar a síntese (por exemplo, dinâmica, custo ou Gauss–Newton) exige novo treino.

Veja também a [seção 6 do documento diretor](../architecture/ControlLab_Web_2.0_Controle_Otimo_Harmonico.md#6-fase-5--controle-aproximado-sem-malha-de-6-a-20-estados) para os detalhes numéricos e critérios de aceite.


### Configurar as redes

No modo experimental, abra **Arquitetura das redes**. Escolha de uma a três camadas ocultas para cada rede, com 1 a 128 neurônios em cada camada. O padrão continua sendo duas camadas de 32 para o ator e para o crítico. O diagrama indica o que é treinado (pesos e vieses) e o que é fixo (normalização, ativações e escalas). Só o ator produz o comando, limitado pela caixa de atuação. A saída do crítico é o valor harmônico estimado, não o custo em segundos.

Cada rede precisa ter menos parâmetros que os pontos efetivos usados para ajustá-la, inclusive após excluir amostras sem ação admissível no caso do ator. Uma rede maior também pode exigir mais memória e tempo. Ao trocar a arquitetura, prepare e treine de novo. O arquivo de projeto guarda as duas topologias; projetos anteriores mantêm o padrão.

Para comparar uma camada de 64 neurônios com duas de 32, mude só a rede que quer estudar. Mantenha semente, pontos, atualizações, integração e partidas. Como a inicialização e o embaralhamento compartilham um gerador, mudar uma largura pode mudar os sorteios seguintes mesmo com a mesma semente; repita com outras sementes. Compare tempo, chegadas e permanência no alvo além da perda de treino. Aumentar a rede não corrige, por si só, uma política que recebeu exemplos de ação ruins.


### Comparar a seleção de ações sem retreinar

Em **Partidas e janela da bateria obrigatória**, selecione **MLP (ator)** ou **Enumeração (crítico)**. No primeiro caso, a ação sai diretamente da rede do ator. No segundo, a bancada prevê um passo para cada ação do catálogo e escolhe a de menor custo previsto pelo crítico; não usa o ator nem o Gauss–Newton. São três ou cinco níveis por entrada, com até 81 combinações. Essa busca não usa uma malha de estados.

Se já tiver pesos, mude a regra e selecione **Repetir testes sem retreinar**. Compare as mesmas partidas e os tempos de chegada, permanência e decisão. Projetos anteriores abrem com MLP por padrão. Sem estabilização local, nenhuma das regras muda no instante do primeiro contato.

Para um exemplo comparável, abra o [ensaio longitudinal já treinado](https://raw.githubusercontent.com/kozttah/ControlLab_Web/main/docs/manual/assets/vant_longitudinal_6d_ensaio.ctrlab). Com os mesmos pesos e quatro partidas, a MLP permaneceu no alvo em quatro; a enumeração com nove comandos permaneceu em uma e, com 25, em duas. Em algumas partidas a enumeração chegou antes. Não conclua que mais comandos sempre melhoram a trajetória: a busca minimiza o escore de um passo e o crítico é aproximado.

### Informar um ponto e comparar a estabilização local

Em **Alvo e custo instantâneo**, escolha **Ponto com estabilização local** e informe as coordenadas desse ponto. A caixa manual continua disponível. Em **Referências constantes e comparação local**, indique apenas os estados de referência que não mudam naquele trecho. A bancada calcula o equilíbrio, a ação de equilíbrio, o ganho LQR discreto e uma região em torno do ponto. Se o alvo não admitir equilíbrio ou a região não puder ser construída e verificada, a bancada informa a recusa. Ela não desloca automaticamente o ponto.

A região é **verificada numericamente em amostras**, não certificada para toda a planta não linear. Não interprete o controle nos instantes de comando como garantia entre amostras. Para primeiro contato, deixe valor terminal zero; a extensão quadrática está disponível no caso compatível e muda o problema. O custo do problema fora do alvo não é trocado pelo custo do regulador local.

Compare o mesmo alvo com e sem LQR local. Ao desmarcar a ação local, a lei externa segue ativa; a solução em malha ou os pesos salvos são preservados. Leia separadamente a chegada e os custos antes do contato e, depois, a permanência, saídas, retornos e trocas da ação. Essa opção também se aplica a partidas que já começam dentro da região.

### Testar o GPI direto com diferenciação reversa

No modo sem malha, em **Método de treino**, escolha **GPI direto (experimental)**. O **GPI com ajuste por alvos (legado)** continua disponível. Arquivos anteriores mantêm o treino legado quando não indicam outro método. Não há alteração na rota de 1 a 5 estados nem na linha estável 1.x. A rota direta aceita até oito entradas de controle, mas as estimativas de pontos, tempo de cálculo e memória ainda podem impedir um ensaio. O treino legado aceita até quatro entradas.

No GPI direto não há catálogo de comandos para gerar rótulos, nem regressão do ator a um professor. Gauss–Newton fica indisponível nesse treino. A cada bloco, congele o ator para calcular sucessores do modelo e ajuste o crítico a alvos harmônicos com o valor anterior congelado. Depois congele o crítico e ajuste o ator diretamente para reduzir o escore de um passo. O ponto de partida é de 40 épocas do crítico e 80 do ator, sem aquecimento. Em **Épocas do crítico por bloco**, escolha **1 época** (B1) ou **5 épocas** (B5). A cada bloco o ator recebe duas épocas por época do crítico, inclusive no último bloco parcial. Mudar B altera a frequência de alternância, não essa proporção.

Para um sucessor y previsto com o comando retido e custo integrado g, o escore é H(g,w) = 1 − (1 − w)/(1 + g(1 − w)), em que w é o valor harmônico no sucessor. O ajuste do ator deriva tanto w quanto g em relação ao comando, passando pelos quatro estágios de cada subpasso RK4 e pela quadratura trapezoidal do custo. A fita guarda as operações da expressão validada, e os produtos vetor–Jacobiano acumulam a sensibilidade sem montar a matriz Jacobiana completa por amostra. A transformação harmônica não é substituída pelo erro quadrático da dinâmica. A derivada usa o ramo ativo: na região com valor terminal zero, a contribuição terminal tem gradiente zero; com extensão quadrática admissível, inclui a derivada da extensão. A fronteira de contato não é suave. Uma transição rejeitada tem escore sentinela 1 e gradiente local zero. Isso não fornece uma direção que recupere a admissibilidade.

**Experimento sugerido:** compare GPI legado sem Gauss–Newton, GPI direto B1 e GPI direto B5 com a mesma planta, redes, perfis de recurso, integração e partidas de teste. Registre os orçamentos do crítico e do ator separadamente: o legado usa outro esquema de ajuste, então igualar as épocas do crítico não iguala esforço. Repita com sementes pareadas. Leia o histórico de amostras inválidas e o orçamento de avaliações no modo direto; confira também chegadas, custo até o contato e permanência após ele. A enumeração segue disponível apenas como regra de execução independente na bateria, com três ou cinco níveis por entrada e no máximo 81 ações conjuntas. Em sistemas com muitas entradas, essa opção pode exceder o limite mesmo quando é possível treinar o ator direto; escolha **MLP (ator)**.

**Recursos:** o perfil Desktop usa tetos de 256 MiB estimados, 32 milhões de avaliações de dinâmica estimadas e 32 mil pontos de traçado. O perfil Móvel usa 64 MiB, 4 milhões e 12 mil, respectivamente. O custo da passagem reversa entra no orçamento; os números não são medições de RAM ou tempo. Use **Verificar configuração** antes do treino e inicie com um ensaio menor se houver recusa. Um ensaio numérico curto verifica o fluxo, não demonstra superioridade de B1, B5 ou do GPI direto, nem certifica a aproximação, estabilidade ou alcance.


### Configurar a VI harmônica e a perda do ator

Em **Experimental · sem malha, 6 a 20 estados**, escolha **VI harmônica + refinamento do ator** em **Método de treino**. São dois treinos separados. Isso não migra arquivos anteriores nem troca o método de exemplos reabertos. A **GPI com ajuste por alvos (legado)**, a **GPI direto (experimental)** e a malha de 1 a 5 estados continuam com seus fluxos próprios.

1. Confira modelo, limites, alvo, passo e custo. Configure a arquitetura do crítico e as épocas da VI (referência: 160). Use **Verificar orçamento do crítico** e **Treinar crítico**. A VI atualiza seu valor com o crítico da época anterior congelado, buscando o menor escore harmônico encontrado entre comandos admissíveis, sem consultar ou treinar o ator. Gauss–Newton é opcional nessa etapa, não no diagnóstico. O histórico não certifica mínimo global, estabilidade ou otimalidade.
2. Após o treino, confira **Crítico treinado**. Só então aparecem arquitetura e perda do ator. Enquanto não concluir a segunda etapa, o crítico fica apenas na sessão da aba: mantenha-a aberta e não recarregue a página. Alterar planta, custo, alvo, discretização, arquitetura do crítico ou parâmetros da VI pode exigir novo crítico; editar só o ator ou a bateria não exige.
3. Abra **Personalizar perda do ator** e escolha um **Atalho de reprodução**. A lista mostra o identificador e os termos da perda. A sugestão D16 usa 80 épocas de pré-treino, 100 de refinamento e horizonte de 16 passos; se usar REINFORCE, a sugestão de desvio de exploração antes da tanh é 0,12. Zero épocas desativa uma etapa; em cada etapa ativa, deixe pelo menos um peso positivo. O horizonte de 1 a 64 passos pertence à perda, não limita o objetivo de horizonte infinito. Use **Restaurar configuração sugerida** quando quiser voltar à sugestão do custo.
4. Use **Verificar orçamento do ator** e **Treinar e refinar o ator**. O motor verifica o crítico e seus pesos, calcula o professor guloso admissível com o crítico congelado e treina só o ator. A bateria então avalia a regra escolhida: **MLP (ator)** ou **Enumeração (crítico)**, quando o catálogo couber em 81 ações conjuntas. Leia chegada, custo até contato e permanência separadamente.
5. Cada treino tem seu próprio limite de **15 minutos** na interface. Verifique os dois orçamentos: a estimativa não mede RAM ou tempo real, e termos de trajetória podem dominar o ajuste do ator. **Aplicar orçamento menor**, quando oferecido, reduz as épocas da etapa em foco após o clique, sem mudar o horizonte, os termos, os pesos ou o custo físico. Verifique de novo antes de iniciar. Para arquivar pesos e resultados, conclua as duas etapas, guarde o ensaio completo em **Registro no Workspace** e use **Salvar .ctrlab**. Guardar só a configuração não inclui os pesos.

### Termos da perda e comparação com crítico congelado

A perda de cada etapa é uma soma ponderada, sem renormalização: aR·R + aB·B + aC·C + aD·D + aE·E. Os pesos do treino não alteram Q, R ou o termo temporal do custo físico. Aqui, **R** na lista abaixo é o nome do termo de regressão, não a matriz de peso de comando. Escreva Q̄(x,u) = H(g,w) para o escore harmônico do passo, π(x) para o comando da rede e u_g(x) para a melhor proposta encontrada com o crítico congelado.

- **R · Regressão para o comando guloso:** média de (π(x) − u_g(x))² por componente, com comandos normalizados.
- **B · Diferença de escore de Bellman:** média de max(0, Q̄(x,π(x)) − Q̄(x,u_g(x))); a contribuição derivada é zero no empate.
- **C · Gradiente determinístico:** média de Q̄(x,π(x)) nos estados visitados ativos, sem diferenciar como os estados foram visitados.
- **D · Retropropagação na trajetória:** média do retorno harmônico pela trajetória, diferenciando o efeito de ações e estados no modelo até contato, violação ou truncagem no horizonte.
- **E · REINFORCE:** usa retorno estocástico centrado, vezes log da densidade da amostra antes da tanh. Diferencia só essa log-densidade, mantendo fixos amostra, estados e vantagem. O diagnóstico usa comando determinístico.

O D16 usa R+B no pré-treino e R+B+D no refinamento. O peso sugerido de R é 1; cada termo de retorno ativado no atalho parte de 0,5 em tempo mínimo (ou custo livre), ou de 50 no quadrático estruturado. Confira as escalas para custo livre. Alterações manuais são mantidas ao trocar a forma do custo; reaplique a sugestão apenas quando quiser. A usa só R; B usa R+B; C usa R seguido de R+C; C+, D2/4/8/16, E e F mantêm R+B e acrescentam no refinamento C, D, E ou D+E, respectivamente.

**Comparação com o crítico congelado.** Depois de obter pesos com VI, mude apenas a perda do ator ou sua topologia e use **Treinar e refinar o ator**. O motor confere a assinatura da configuração do crítico e a assinatura dos seus pesos; não recalcula épocas do crítico quando elas são compatíveis. Alterações na planta, custo, arquitetura do crítico ou dados do treino da VI exigem novo crítico. Mesmo com o mesmo crítico, o novo ator precisa de nova bateria. Mantenha partidas, regra de execução e horizonte de observação ao comparar. Guardar o ensaio completo em .ctrlab preserva a configuração e os pesos; guardar só a configuração não permite reaproveitar o crítico.

**O que foi observado no VANT da galeria.** Na comparação com o mesmo crítico por semente, o D16 teve cinco permanências em oito ensaios de tempo mínimo e oito em oito no quadrático; o atalho B teve quatro e cinco, respectivamente. E e F tiveram seis no tempo mínimo. Foram só quatro partidas distintas, duas sementes e execução em CPython, sem estabilização local. O D16 também levou mais tempo para ajustar. Use a sugestão como ponto de partida, não como melhor escolha para toda planta. Veja o [protocolo, resultados por semente e custos nos sucessos comuns](./Ensaio_VANT_VI_Fase_10.md).

Veja a [Fase 10 do documento diretor](../architecture/ControlLab_Web_2.0_Controle_Otimo_Harmonico.md#11-fase-10--vi-harmônica-e-perda-configurável-do-ator) para as derivadas e o protocolo de comparação. A regressão em pontos amostrados não herda uma garantia de contração do operador exato. Uma configuração bem-sucedida em um ensaio não prevê o resultado em outra planta, com outras sementes ou em outro dispositivo.

## Inspecionar a política depois da síntese ou treino

Na área de resultados, informe uma condição inicial física (todas as coordenadas) e simule a política atual. Na malha, a simulação continua usando a solução retida; no modo sem malha, usa os pesos, a regra de ação e a configuração do último ensaio, sem treinar novamente nem substituir a bateria obrigatória. O tempo de chegada, a janela de permanência e os subpassos são os do último ensaio sem malha.

Para modelos com pelo menos dois estados, escolha dois eixos distintos e **Seção** ou **Projeção dos conjuntos de nível**, depois clique em **Atualizar gráfico**. A seção fixa as demais coordenadas nos valores editáveis; a projeção busca o menor valor harmônico sobre elas. Em dimensões superiores a dois, a implementação calcula o mínimo em um conjunto limitado de amostras determinísticas: a projeção é aproximada, não certifica um conjunto de atração, e um valor baixo projetado não implica valor baixo para todas as coordenadas ocultas. Em 2D, os dois modos coincidem. A malha adaptativa nativa continua visível na representação 2D original. Quando há uma trajetória, ela é mostrada nos eixos selecionados (projetada).

### Ensaio WebGPU experimental (pré-validação)

Na galeria, carregue **WebGPU experimental · variante térmica acoplada 6D**. A opção é explícita, não faz parte do Automático. Use **Treinar crítico e ator (WebGPU)** para executar o treino conjunto somente com a perda de gradiente determinístico configurada. A preparação valida o perfil; a disponibilidade do dispositivo é confirmada ao iniciar o treino. Na área de resultado, os contadores de operações e o diagnóstico em malha fechada ajudam a verificar o que realmente executou; a simulação após treino continua em Python. O perfil generalizado ainda não foi validado em GPU física. Uma falha não implica substituição pelo motor Python ou Rust: escolha outro motor explicitamente. Consulte o [adendo técnico](../architecture/FASE_13_INSPECAO_WEBGPU_PRODUTO.md).
