# Controle ótimo na prévia 2.0

**Aba 8 · Roteiro prático | Beta para estudo e demonstração**

Este suplemento acompanha a [prévia 2.0](https://kozttah.github.io/ControlLab_Web/preview/) do ControlLab Web. As bancadas da versão estável 1.x continuam no manual de uso próprio.

## 1. Tempo mínimo com um integrador

Na aba **Controle Ótimo**, escolha **Integrador 1D · tempo mínimo** na **Galeria de exemplos** e clique em **Carregar exemplo**.

- Estado x entre −1 e 1 m, ação u entre −1 e 1 m/s e dinâmica **ẋ = u**. O alvo é x = 0. A malha tem **17 nós** e o catálogo tem três ações: −1, 0 e 1.
- **Passo da síntese Δt (s): 0,125**. Deixe **Custo ℓ(x,u)** vazio: o motor usa ℓ = 1, de modo que o custo acumulado mede o tempo.
- Use **Verificar configuração** para conferir a grade e a estimativa de recursos. Em seguida, escolha **Calcular política**. O integrador é um caso em que se pode conferir o resultado à mão.

De x₀ = 0,5 m, o menor tempo até zero é **J = 0,5 s**, com u = −1 m/s enquanto a ação é aplicada. O valor armazenado pela transformação harmônica é **V̄ = J/(1 + J) = 1/3**. O valor é o mesmo nas duas observações abaixo.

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
