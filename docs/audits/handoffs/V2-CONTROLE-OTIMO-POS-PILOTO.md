# Controle ótimo da prévia: retorno do primeiro teste

Escopo: ajustes na bancada 2.0. A linha estável, as APIs existentes, a classificação de convergência e a HJB estacionária permanecem inalteradas.

| Ponto | Alteração e evidência |
| --- | --- |
| Interface | Painéis RPC e insumos tipados legados ocultos apenas na nova bancada. O registro no Workspace continua disponível. Limite de refinamentos e tolerância adaptativa desabilitados na malha uniforme; valores digitados voltam ao selecionar a adaptativa. |
| Malha | 1D e 3D usam intervalos não uniformes e interpolação positiva de até d+1 vértices. A triangulação local 2D foi preservada; 4D e 5D permanecem em malha uniforme. |
| Indicador | Amostras fora dos nós com o operador de Bellman ótimo. A amplitude por direção orienta a divisão; o máximo amostrado continua sendo um diagnóstico, sem certificar o erro. |
| Recursos | Produto cumulativo antes de alocar a malha refinada, sujeito aos tetos simultâneos de nós, pares e memória. A malha 3D não é uma octree: um novo nó em um eixo acrescenta um plano. |
| Solução e observação | Validação independente da transição de 0,125 s e valor harmônico 1/9 em 1D e 3D. A permutação do eixo ativo em 3D produz 45→54→63 nós e refina somente esse eixo no caso ensaiado. |
| Regressão | 87 testes nativos no conjunto independente F9. Pyodide em Chromium: 10 testes de oráculo/fluxo web, mais um ensaio 3D pelo formulário em 390 px até a chegada ao alvo e um uniciclo padrão 3D. No uniciclo padrão, a malha cresceu 343→504→704, o defeito amostrado caiu de 0,729 para 0,285, e o alvo foi atingido em 1 s. A política convergiu na última malha; o refinamento parou pelo limite de níveis. O ensaio 3D não usa o modelo particular do uniciclo. |
| Documentação | README, proposta da bancada e suplemento Markdown/PDF atualizados. A Wiki já aponta para o suplemento canônico; a página da Wiki não duplica os limites da malha. |

Parecer F9: aceito no escopo acima, sujeito à validação da integração e do deploy da prévia.
