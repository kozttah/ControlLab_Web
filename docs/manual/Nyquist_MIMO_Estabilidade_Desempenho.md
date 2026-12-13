# Nyquist MIMO, estabilidade robusta e desempenho robusto

O mesmo controlador vai passar por três perguntas: a malha nominal é estável? Ela permanece estável para uma família de plantas? E o desempenho continua aceitável nessa família?

| Pergunta | O que observar |
| --- | --- |
| A planta nominal com este $K$ é internamente estável? | Nyquist generalizado do retorno de malha e polos internos da realização. |
| Qual variação de modelo a malha suporta sem perder a estabilidade? | Norma do mapa que retorna ao bloco de incerteza, ou cota de $\mu$ quando há estrutura. |
| Com a variação declarada, a malha atende à meta $\gamma_\star$? | Mapa conjunto com o bloco de desempenho; uma cota abaixo de 1 certifica a meta. Uma planta admissível que viole a meta a refuta. |

## 1. Comece com um controlador de sensibilidade mista

1. Na [prévia 2.0](https://kozttah.github.io/ControlLab_Web/preview/), abra **Frequência MIMO** e carregue a planta de destilação 2×2 de exemplo.
2. Em **Projeto H∞ · Sensibilidade mista**, tente $W_S$ com ganho DC 2, frequência de banda 1 rad/s e $M_S=2$, $W_U=1$ e $W_T$ com corte 10 rad/s e $M_T=1{,}5$. Como a síntese testa uma meta fixa, comece com $\gamma_\star=1{,}5$. Registre o $K$ sintetizado no Workspace.
3. No **painel de análise**, selecione esse $K(s)$ em vez de $K=I$. Use realimentação negativa, o retorno de saída $L_o=GK$ e abra **Nyquist MIMO da malha nominal** e clique em **Calcular Nyquist MIMO**. Anote o resultado de estabilidade interna nominal. O controlador selecionado é a escolha que vale para a análise; sintetizá-lo ou registrá-lo não substitui essa seleção.
4. Em **Robustez a incerteza de modelo**, mantenha o mesmo controlador, escolha **Multiplicativa na entrada**, **Bloco cheio**, $W=0{,}30$, e analise o controlador selecionado. Anote o raio de estabilidade certificado. Agora, em vez de alterar $K$, compare a análise de desempenho com uma meta larga e outra menor, com pesos idênticos. Assim se evita confundir a mudança na especificação com a mudança no controlador.
5. Se usar um LQG registrado e compatível, repita a partir do passo 3. Não compare números obtidos para sinais, escalas ou famílias de incerteza diferentes.

O Nyquist da malha a fechar examina $\det(I+L_o)$ em torno da **origem**; uma convenção equivalente plota $\det(I+L_o)-1$ em torno de $-1$. O mapa traçado é o retorno de malha, não a transferência já fechada. A identidade $\det(I+GK)=\det(I+KG)$ vale também para $G$ retangular, mas não autoriza a troca da posição da incerteza em MIMO. As voltas, a contagem de polos no semiplano direito e a orientação do contorno têm de ser lidas juntas. Uma representação entrada-saída pode esconder modos internos; em casos marginais ou mal postos, a figura sozinha não certifica estabilidade. [MacFarlane e Postlethwaite (1977)](https://doi.org/10.1080/00207177708922217)


## 2. Um exemplo com resposta conhecida

Agora troque para uma planta cuja resposta pode ser conferida à mão. Registre a realização contínua abaixo no Workspace (passo de amostragem vazio). Selecione-a para **Frequência MIMO**. Use **Realimentação unitária (K = I)** e sinal negativo.

    A = [[-1, 0], [ 0,-1]]
    B = [[ 1, 0], [ 0, 1]]
    C = [[-1, 0], [ 0,-1]]
    D = [[ 2, 0], [ 0, 3]]

Assim, $G=\operatorname{diag}((2s+1)/(s+1),(3s+2)/(s+1))$. Usaremos a mesma lei $u=e=r-y$ em todos os testes. Na bancada robusta, use incerteza multiplicativa **na entrada** com $W=0{,}25$, bloco complexo **cheio**, $d=\Delta u$, $\lVert\Delta\rVert_\infty\le 1$ e modelo $y=G(u+0{,}25d)$.

### A. O que o Nyquist diz

$$
\det(I+GK)=\frac{(3s+2)(4s+3)}{(s+1)^2}.
$$

No nominal, os dois polos do retorno aberto estão em $-1$, e os polos internos fechados estão em $-2/3$ e $-3/4$. As voltas em torno do ponto crítico devem somar zero. O determinante vale 6 em DC e tende a 12 em alta frequência. Como o termo direto da malha é não nulo, não se espera que o determinante tenda a 1.

Só a curva nominal não fala por toda a família. É possível usar Nyquist mais exclusão de zeros: partindo de uma interconexão internamente estável, percorremos a família por uma homotopia bem posta; sem cruzamento do ponto crítico ou perda de boa colocação em alta frequência, a contagem de polos instáveis não muda. Aqui, usamos o retorno de incerteza para verificar essa propriedade em toda a família de uma vez.

### B. O que o ganho pequeno diz

No teste de estabilidade robusta, abra $\Delta$ e zere $r$. O mapa de $d$ para $u$ é

$$
M_{\Delta}(s)=-0{,}25\,G(s)(I+G(s))^{-1}.
$$

A norma $H_\infty$ do retorno é $0{,}1875$, atingida no limite de alta frequência no segundo canal. Como é menor que 1, o sistema fecha de forma bem posta e permanece internamente estável para toda a bola declarada de perturbações. O raio exato nas hipóteses de bloco complexo dinâmico cheio é $1/0{,}1875=16/3$; a bancada informa um limite inferior numérico que pode ficar um pouco abaixo. Na fronteira desse raio, com o peso multiplicado por $16/3$, $\Delta=\operatorname{diag}(0,-1)$ torna singular o fechamento direto no segundo canal. [Ganho pequeno e $\mu$ para blocos complexos: Packard e Doyle (1993)](https://doi.org/10.1016/0005-1098(93)90175-S)

### C. A estabilidade robusta não resolve a meta de desempenho

Defina $z=[e;\,0{,}1u]$, com $W_e=1$ e $W_u=0{,}1$ em todos os canais. Use a mesma planta, o mesmo $K=I$ e a mesma incerteza.

| Ensaio | Resultado de referência |
| --- | --- |
| Nominal, $\Delta=0$ | $\lVert T_{r\to z}\rVert_\infty=0{,}502494$. |
| Meta rígida $\gamma_\star=0{,}55$ | A perturbação constante admissível $\Delta=-I$ produz ganho $0{,}574279$ em DC no primeiro canal. É um contraexemplo à meta. |
| Meta $\gamma_\star=0{,}59$, mapa aumentado sem escala | Norma $1{,}018001>1$: o teste por $\bar{\sigma}$ sem escala não certifica a meta. |
| Mesma meta, mapa aumentado com a escala $D$ abaixo | Norma $0{,}976784<1$: desempenho robusto certificado, sem alterar o controlador. |

Para reproduzir na bancada, abra a seção de meta de desempenho no painel de robustez, marque **Testar também o desempenho do controlador selecionado ao analisar**, informe os dois pesos constantes e compare os alvos 0,55 e 0,59 com **Analisar exemplo K = I**, sem acionar nova síntese. O oráculo abaixo fornece um escalonamento explícito; a interface informa as duas cotas verificadas. A busca pode encontrar uma escala ligeiramente melhor que a do cálculo abaixo. Se a busca indicar “não certificado” em 0,55, é a perturbação $-I$ que prova a violação. Uma cota superior acima de 1, sozinha, não prova isso.

**De onde vem a diferença?** Para transformar desempenho robusto em um problema de estabilidade robusta, adicione um bloco fictício $\Delta_{\mathrm p}$ de $z/\gamma_\star$ de volta a $r$. A estrutura a preservar é $\operatorname{diag}(\Delta,\Delta_{\mathrm p})$. O primeiro bloco muda a planta; o segundo testa a meta. Mesmo quando $\Delta$ é cheio, fundir os dois blocos com entradas independentes em um bloco cheio único alarga o conjunto testado. O máximo valor singular do mapa aumentado, se for menor que 1 em toda a faixa, ainda certifica a meta pelo ganho pequeno. Quando ele passa de 1, usar cotas de $\mu$ com a estrutura preservada pode evitar o conservadorismo. [Doyle (1982), *Performance and robustness analysis for structured uncertainty*](https://doi.org/10.1109/CDC.1982.268218)

## 3. Reproduza a conta sem depender da iteração D–K

Sejam $S_i=1/(1+G_i)$, $T_i=G_i/(1+G_i)$, $c=\sqrt{1+0{,}1^2}/\gamma_\star$ e $W=0{,}25$.
O retorno em cada canal, de $[d_i;r_i]$ para $[u_i;e_i/\gamma_\star;0{,}1u_i/\gamma_\star]$, é de posto um. Em $M_{\rm esc}=D_L M D_R^{-1}$, use

$$
D_L=\operatorname{diag}(\alpha I_2,I_4),\qquad
D_R=\operatorname{diag}(\alpha I_2,I_2).
$$

O bloco fictício liga 4 saídas de desempenho a 2 entradas de referência. O mesmo ganho escalar aparece nos dois lados de cada bloco, com dimensões próprias.

Cada submapa escalado tem norma ao quadrado

$$
(\alpha^2+c^2)\left(\frac{W^2|T_i|^2}{\alpha^2}+|S_i|^2\right).
$$

Para $G_i=(a_i s+b_i)/(s+1)$, essa expressão é uma razão afim em $\omega^2$, com denominador positivo. Basta conferir $\omega=0$ e $\omega\to\infty$ em cada canal. Com $\gamma_\star=0{,}59$, a norma escalada é $1{,}018001$ para $\alpha=1$ e $0{,}976784$ para $\alpha=2/3$, nos dois casos no primeiro canal em DC. Para $\Delta=-I$, o primeiro canal tem $S_1(0)=1/(1+0{,}75)=4/7$, daí o ganho de $0{,}574279$. O script [reproduzir_nyquist_mu.py](https://github.com/kozttah/ControlLab_Web/blob/main/docs/manual/assets/reproduzir_nyquist_mu.py) repete as comparações pelo quadrado da norma, com aritmética racional e sem usar o solver do projeto.

No passo D de uma síntese, a busca de escala desempenha o papel de $\alpha$ neste exemplo. No passo K, a escala fica fixa e a planta aumentada volta à síntese $H_\infty$. Uma escala dinâmica pode ajudar quando as razões entre canais mudam muito com a frequência. A grade orienta a busca, mas o filtro ajustado e o controlador recuperado é que precisam passar no teste em toda a faixa. Nem a iteração nem a redução posterior de ordem dispensam essa verificação. [Processo D–K](https://www.mathworks.com/help/robust/ug/d-k-iteration-process.html)

Na bancada, **Dinâmica com inversa estável** começa em ordem 1 por bloco. A ordem só sobe quando a meta não foi certificada ou o pico do ajuste na grade supera em mais de 10% o pico da escala ponto a ponto. Você pode limitar a ordem a 1 para comparar, ou escolher de 2 a 4 (padrão 3). O resultado mostra a ordem da escala retida e a maior ordem testada. Uma ordem maior nem sempre ajuda; se a nova escala não melhorar a cota verificada, fica a melhor anterior.
