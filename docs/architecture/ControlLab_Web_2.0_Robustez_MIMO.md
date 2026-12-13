# ControlLab Web 2.0 — Proposta técnica: robustez na bancada MIMO

**Escopo:** Aba 4 · prévia 2.0 · sistemas LTI contínuos. A linha estável 1.x não muda. Esta proposta não é registro de implementação, teste ou aceite.

## 1. Dois problemas, dois fluxos

O fluxo existente, documentado na [ADR-012](ADR-012-hinf-riccati-stable-subclass.md), é **Projeto H∞ · Sensibilidade mista**. Ele sintetiza um controlador para a planta generalizada nominal, com canais ponderados \(W_S S\), \(W_U KS\) e \(W_T T\). Manter ações, formatos e diagnósticos existentes; explicar junto ao botão que o \(\gamma\) exibido se refere ao mapa nominal ponderado. Pesos podem representar objetivos motivados por robustez, mas não substituem a definição explícita da família a certificar.

Criar ao lado o fluxo **Robustez a incerteza de modelo**, com ações distintas: **Analisar um controlador** e **Sintetizar com incerteza**. O usuário escolhe a planta nominal no Workspace, configura uma fonte de incerteza e pode indicar especificações de desempenho. A mesma configuração alimenta a equação, o diagrama, o motor e o relatório.

## 2. Modelo e convenções

Seja \(G_0\) uma planta com \(m\) entradas e \(p\) saídas. Escrever \(E=W_L\Delta W_R\), com pesos estáveis próprios e unidades declaradas pelo usuário. Começar com um peso escalar positivo, constante ou racional, aplicado no lado \(W_L\) como ganho/filtro vezes identidade, \(W_R=I\). O contrato não deve confundir esse perfil com suporte a pesos MIMO gerais. Normalizar \(\|\Delta\|_\infty\le1\); a amplitude física vem do peso. Incerteza complexa dinâmica e incerteza paramétrica real constante são classes distintas. Não interpretar um bloco complexo como prova exata sobre parâmetros reais.

| Seleção | Família | Entrada \(q\) e reinjeção de \(d=\Delta q\) |
| --- | --- | --- |
| Aditiva | \(G=G_0+E\) | \(q=W_Ru\); somar \(W_Ld\) à saída de \(G_0\). \(\Delta\) tem dimensão \(p\times m\) com as identidades do perfil inicial. |
| Multiplicativa na entrada | \(G=G_0(I_m+E_i)\) | \(q=W_Ru\); somar \(W_Ld\) antes de \(G_0\). \(\Delta\) é \(m\times m\). |
| Multiplicativa na saída | \(G=(I_p+E_o)G_0\) | \(q=W_R y_0\), com \(y_0=G_0u\); somar \(W_Ld\) a \(y_0\). \(\Delta\) é \(p\times p\). |

Com \(u=-Ky\) e \(S_o=(I_p+G_0K)^{-1}\), o mapa nominal de retorno \(d\to q\), após verificar a boa formulação algébrica, é respectivamente \(-W_RKS_oW_L\), \(-W_RKS_oG_0W_L\) e \(-W_RG_0KS_oW_L\). O sinal global desaparece na norma do retorno, mas importa na montagem do laço. Usar os sinais explicitamente no diagrama e nos oráculos. \(w\) é um sinal exógeno; \(z\) é desempenho; nenhum dos dois é \(d\) ou \(q\).

**Estrutura.** Começar com bloco complexo cheio e com blocos complexos independentes em diagonal, iniciando por escalares independentes em dimensão 2×2. Explicar o que fica proibido na segunda configuração (acoplamento por \(\Delta\)). Repetição do mesmo parâmetro e blocos reais/mistos exigem contrato, algoritmo e testes próprios; não rotular uma aproximação complexa como análise μ real. Rejeitar combinações sem suporte com uma mensagem específica.

### Diagramas das três topologias (porta de incerteza)

O caminho de realimentação de K é compartilhado. As setas abaixo mostram os sinais do ramo de incerteza e a posição do somador; na interface aparecem também a realimentação e os canais de desempenho.

```mermaid
flowchart LR
  subgraph A[Aditiva]
    ua[u] --> ga[G₀] --> sa((+)) --> ya[y]
    ua -->|q| da[Δ] -->|d| wa[W] --> sa
  end
  subgraph B[Multiplicativa na entrada]
    ub[u] --> sb((+)) --> gb[G₀] --> yb[y]
    ub -->|q| db[Δ] -->|d| wb[W] --> sb
  end
  subgraph C[Multiplicativa na saída]
    uc[u] --> gc[G₀] --> yc0[y₀] --> sc((+)) --> yc[y]
    yc0 -->|q| dc[Δ] -->|d| wc[W] --> sc
  end
```

## 3. Análise e síntese

1. **Bloco cheio, análise:** verificar estabilidade interna nominal antes de calcular a norma do retorno \(M_\Delta\). Com a incerteza normalizada e as hipóteses de ganho pequeno, \(\|M_\Delta\|_\infty<1\) certifica estabilidade robusta; sua recíproca é o raio de estabilidade para o perfil complexo cheio. Tratar norma zero, feedthrough, caso limítrofe e falha numérica explicitamente. Uma grade de \(\omega\) ilustra o resultado; não constitui garantia global. Usar o lema real limitado (BRL) estrito, com certificado de armazenamento verificado e oráculos independentes.
2. **Bloco cheio, síntese:** construir a planta generalizada LFT diretamente a partir da topologia e sintetizar \(K\) para minimizar o retorno incerto (ou exigir retorno menor que 1), em vez de descobrir a margem só depois do projeto nominal. Para desempenho, pode-se acrescentar o canal \(w\to z/\gamma\), e certificar por ganho pequeno o mapa agrupado \([d;w]\to[q;z/\gamma]\). O bloco cheio sobre todos os canais dá condição suficiente conservadora; identificar isso no relatório. Revalidar o controlador nas coordenadas físicas, sem presumir que qualquer problema LFT atende ao DGKF existente.
3. **Estruturada, análise:** apresentar cota superior de μ via escalonamento compatível com a estrutura e, se calculada, cota inferior por testemunho verificado. Ausência de testemunho não é prova de robustez. Especificar se a evidência é da grade ou de toda a faixa; uma norma certificada após escalonamento admissível pode dar cota global. Não chamar as cotas de μ exato.
4. **Estruturada, síntese:** alternar síntese H∞ e escalonamento admissível (D–K; indicar se D for somente constante). Escalonamentos dinâmicos só entram com realização estável, inversão e validação global verificadas. Registrar cada iteração, limites e o melhor candidato revalidado; não prometer ótimo global nem chamar uma análise de síntese. Progresso e cancelamento seguem o Worker existente, com cálculo NumPy/SciPy via Pyodide.
5. **Saída:** separar \(\gamma_\mathrm{nom}\), margem de estabilidade robusta e, se solicitada e certificada, cota de desempenho robusto. Mostrar claramente *certificado*, *não certificado*, *contraexemplo verificado* ou *inconclusivo*. Não confundir “o método não certificou” com “a planta é instável”.

### Verificação numérica de faixa inteira

A equação algébrica de Riccati fornece **um candidato** a armazenamento. Após torná-lo estrito, verificar na realização original, sem cancelamento de estados, \(P\succ0\) e
\[
\begin{bmatrix}
A^\top P+PA & PB & C^\top \\
B^\top P & -g^2I & D^\top \\
C & D & -I
\end{bmatrix}\prec0.
\]
O erro da formação da LFT também entra na verificação: produtos e somas têm envelopes absolutos, o fechamento algébrico é conferido por resíduo e cota da inversa, e a congruência do escalonamento propaga o erro. Isso protege o teste mesmo se o modelo arredondado parecer mais estável que o original. A análise parte das matrizes explícitas em precisão dupla. O perfil não converte funções de transferência automaticamente: aparar um coeficiente pequeno de feedthrough pode mudar o problema após a aplicação do peso. O filtro de primeira ordem é montado diretamente em espaço de estados a partir dos ganhos DC, de alta frequência e da frequência de canto. A fatoração de Cholesky é conferida por resíduos e margem sobre o erro de cálculo; falha de Riccati, fatoração ou margem não é prova de que o nível \(g\) é inviável. Realizações mal condicionadas podem ficar inconclusivas. A grade só informa o pico observado e guia o escalonamento D. A primeira auditoria encontrou um falso certificado usando apenas os autovalores do Hamiltoniano: um modo estreito sob uma similaridade mal condicionada pode deslocar numericamente o par imaginário. Esse caso está no teste de regressão com forma de transferência conhecida. Base para o BRL: [Boyd, El Ghaoui, Feron e Balakrishnan, §2.7.3](https://www.web.stanford.edu/~boyd/lmibook/).

Referência metodológica para D–K e o papel das cotas: [MathWorks, D-K Iteration Process](https://www.mathworks.com/help/robust/ug/d-k-iteration-process.html).

## 4. Jornada e evidência

- Selecionar topologia e estrutura atualiza o SVG e uma descrição textual acessível, além da equação e campos aplicáveis. Rotular \(G_0,K,W,\Delta,d,q,w,z\). Destacar o ponto de reinjeção; não depender só de cor. A 390 px, oferecer um diagrama empilhado ou rolável no próprio painel, sem transbordar a página.
- Reusar a planta de destilação 2×2 da Galeria. Manter \(K\) e o envelope nominal do peso, comparar bloco cheio com erros independentes de atuador. Mostrar que a classe diagonal está contida na cheia, sem exigir melhora estrita em todo exemplo. Depois comparar o nominal e o ressintetizado com os mesmos critérios. Incluir roteiro e caso de falha de certificação.
- Testes analíticos: caso escalar com raio conhecido, planta diagonal com canais exatos, planta MIMO não comutativa para distinguir os dois lados, topologia aditiva não quadrada na análise quando suportada, instabilidade nominal oculta por cancelamento, peso impróprio/instável, dimensões incorretas, feedthrough mal posto e pico fora da malha ilustrativa. Para síntese, comparar realização independente com o retorno reportado e verificar que uma construção nominal estável não é tomada como robusta sem o teste.
- Testes integrados: abrir a bancada, alterar topologia e estrutura, analisar, sintetizar, carregar o exemplo, reabrir o projeto sem confiar em resultados desatualizados, reexecutar e verificar via CPython/Pyodide. Cobrir teclado e tela móvel. Preservar RGA, valores singulares, análise de sensibilidade, síntese nominal e exportações já suportadas.

## 5. Ordem de trabalho e gate

1. **F3/F9 — convenções e oráculos:** construir as interconexões e a análise de bloco cheio; validar os três mapas com modelos obtidos independentemente.
2. **F3/F6 — síntese de bloco cheio:** montar a planta do objetivo escolhido, resolver dentro da classe comprovada e verificar \(K\); anunciar limites.
3. **F3/F6 — estrutura e D–K:** implementar e verificar cotas de μ e alternância com escalonamento admissível. Não encerrar o escopo estruturado com um seletor meramente visual.
4. **F1/F7/F8 — contrato, Worker, diagramas e jornada:** preservar a rota nominal, versionar a configuração, isolar limites e ligar cada desenho ao problema calculado.
5. **F9 — aceite integrado e documentação:** oráculos independentes, CI A–G, navegador desktop/móvel, roteiro e exemplo, README, índice/manual (incluindo versão publicada) e Wiki. Verificar revisão efetivamente servida na prévia; nenhuma alteração na linha estável.

O fechamento distingue explicitamente código implementado, testes realizados e publicação efetiva. Um bloqueio científico, de auditoria ou publicação não é aceite.
