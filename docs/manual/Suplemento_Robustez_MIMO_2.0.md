# ControlLab Web 2.0: robustez na aba Frequência MIMO

**Roteiro da prévia candidata.** A disponibilidade pública depende do aceite e da publicação. A versão estável 1.x não muda.

## Dois projetos diferentes

Em **Projeto H∞ · Sensibilidade mista**, ajuste os pesos de sensibilidade, esforço e saída e informe a meta nominal γ. A síntese por LMI procura um controlador dinâmico que atenda à meta; não minimiza γ por padrão. Não há ali um bloco de variação do modelo. Em **Robustez a incerteza de modelo**, escolha a família que o controlador deve tolerar. O desenho aponta onde a incerteza entra e de que sinal ela se alimenta.

1. Na aba **Frequência MIMO**, carregue a planta de destilação 2×2 de exemplo. Em **Robustez a incerteza de modelo**, selecione **Multiplicativa na entrada**. O sinal do bloco Δ parte do comando; o efeito ponderado por W é somado antes da planta.
2. Selecione **Bloco cheio** e deixe W constante em 0,30. Clique em **Analisar exemplo K = I**. Esse comando não substitui o controlador do Workspace.
3. Troque a estrutura para **Blocos escalares independentes (diagonal)** e repita com os mesmos valores. Agora a incerteza não mistura os canais. Compare as margens mantendo a planta, o peso e o controlador. A cota superior de μ usa um escalonamento D constante, confirmado em toda a faixa de frequências; não é μ exato.
4. Experimente mudar a topologia para **Aditiva** ou **Multiplicativa na saída**. No primeiro caso o ramo recebe o comando e soma o efeito na saída. No segundo, recebe a saída nominal. Para um peso que cresça com frequência, escolha **Dinâmico de primeira ordem**, indique os ganhos DC e de alta frequência e a frequência de canto.
5. Abra **Sintetizar com incerteza e meta de desempenho**. Comece com os pesos de erro 1, esforço 0,10 e γ alvo 1,2. O motor busca um controlador considerando Δ já na síntese. Para blocos diagonais, alterna a síntese H∞ por LMI com escalonamentos constantes ou filtros dinâmicos com inversa estável. Um número finito de passos não assegura ótimo global.
6. Se a meta for certificada, **Registrar controlador** salva K e a configuração da síntese. Selecione-o no topo para analisar. Depois de reabrir um projeto que contenha K, use **Usar configuração salva no controlador selecionado**. O formulário volta, mas o certificado deve ser recalculado para a planta ativa.

**Referência de conferência:** com a planta de exemplo, (K=I) e W constante de 0,30, o limite inferior calculado para o raio multiplicativo na entrada é aproximadamente 5,655 no bloco cheio e 5,833 no diagonal. Ambos certificam W no valor declarado. Serve para conferir a comparação mantendo o resto fixo; não implica que a diferença será grande em qualquer planta.

## Opções da análise e do projeto

- **Nyquist MIMO da malha nominal:** escolhe G e K no painel de análise e plota o determinante da diferença de retorno em torno de zero. O veredito P/N/Z, quando disponível, traz conferência com polos internos. A figura isolada não responde se toda a família ponderada por W é estável.
- **Pesos por canal:** anule o peso de uma saída sem removê-la das medições. Use ganhos constantes ou filtros estáveis próprios de primeira ordem por canal. A escolha **Erro DC zero** põe integrais das saídas selecionadas na malha; não se obtém a mesma coisa escolhendo um polo em zero no filtro de desempenho.
- **Testar também o desempenho:** informe os pesos e γ e analise o controlador atual, sem ressintetizar. Compare a cota do teste conjunto sem escala e a melhor cota certificada com estrutura. Uma cota acima de um não constitui contraexemplo.
- **Reduzir e verificar novamente:** selecione K, configure a ordem e a mesma meta, e compare as cotas do original e do reduzido. Só há um novo controlador disponível para registro se a redução passou na verificação. O truncamento balanceado exige estabilidade do controlador isolado e não reduz os integradores de regulação.

## Como ler a saída

| Indicador | O que responde |
| --- | --- |
| Cota de γ nominal | Quanto a referência w pode amplificar o vetor ponderado z com Δ = 0. |
| Margem de estabilidade robusta | Até que fator no peso W o método garante estabilidade, sem um objetivo de desempenho. |
| Cota de desempenho robusto | Cota do ganho de w para z com a família de incerteza declarada. |
| Cota do teste conjunto | Número adimensional que precisa ficar abaixo de 1 para o certificado conjunto usado aqui. |

Em **Não certificado**, a cota verificada não atingiu a meta. Em **Inconclusivo**, não se obteve uma cota verificável ou um candidato nesse perfil de síntese. Nenhum dos dois é um contraexemplo. Para provocar essa distinção, mantenha o peso declarado e tente sintetizar com γ alvo 0,01. A aba não oferece um candidato sem certificado conjunto para registro. Não confunda a curva amostrada com a verificação em toda a faixa: o motor verifica uma desigualdade de dissipação fora da grade. Realizações mal condicionadas podem ficar inconclusivas.

**Limites do perfil:** LTI contínuo com realimentação negativa e planta fornecida em espaço de estados (sem conversão automática de função de transferência); até quatro canais e 36 estados contando o peso; W escalar constante ou de primeira ordem na interface; bloco dinâmico complexo cheio ou diagonal. O resultado não é μ real/misto. Uma escala dinâmica é admissível para a estrutura LTI complexa, não para uma incerteza arbitrária variante no tempo. A [proposta técnica](../architecture/ControlLab_Web_2.0_Robustez_MIMO.md) descreve os sinais e as condições de aceite.

Para interromper um cálculo, use **Cancelar cálculo**. O Worker pode ser reiniciado; as revisões já salvas no Workspace são recuperadas. Um resultado cancelado não habilita o registro.
