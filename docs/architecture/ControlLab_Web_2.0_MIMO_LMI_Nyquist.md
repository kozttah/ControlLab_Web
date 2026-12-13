# ControlLab Web 2.0 · Projeto por LMI, escalas dinâmicas e Nyquist MIMO

## O que entra na prévia

A bancada **Frequência MIMO** mantém o seletor de controlador do Workspace. A análise de Nyquist usa a planta e o controlador ativos, não o mapa de referência em malha fechada. A estabilidade indicada pelo Nyquist é da interconexão nominal escolhida, com convenção e hipótese do contorno explícitas. Para o argumento, o ponto crítico do determinante `det(I+GK)` é zero (não −1). O critério da malha não certifica tolerância à família sem hipóteses adicionais.

Na síntese nominal e na robusta, aceitar metas fixas, filtros diagonais estáveis próprios por canal e peso zero explícito. Uma saída despenalizada pode continuar medida. Separar o peso de modelagem de Δ dos pesos de desempenho. Usar o motor SDP nativo existente em Pyodide, realimentação dinâmica de saída de ordem plena e verificação independente da recuperação; não exigir as condições de posto da variante de duas Riccati, nem vender a meta como ótimo. A ação integral para regulação DC exata requer modelo interno nas saídas selecionadas; um peso marginal não substitui isso. Esse caso só deve aparecer na interface se a planta generalizada aumentada e o certificado cobrirem explicitamente a arquitetura escolhida.

## Análise e síntese robustas

No canal aumentado, a meta de ganho de desempenho normaliza a saída (z). O bloco fictício de desempenho é independente da incerteza de modelo, inclusive quando esta é bloco cheio. Ganho pequeno no mapa aumentado sem escala constitui teste suficiente, não necessário. A comparação estruturada usa limites superiores de μ, não μ exato nem grade como prova. Para uma porta retangular, o mesmo filtro escalar admissível multiplica identidades dos tamanhos correspondentes à esquerda e à direita do bloco.

No passo D, o ajuste em frequência orienta a busca de escala constante ou filtro real-racional estável, bipróprio e de fase mínima. O inverso é obtido da mesma realização. No passo K, a escala é fixa e a síntese usa a LMI. Encerramento por meta certificada, limite de iterações ou estagnação; preservar o melhor candidato verificado. Nenhum desses limites prova inviabilidade global. Após reconstrução, testar a realização completa no domínio todo, incluindo malha algébrica, estabilidade interna e margem sobre o erro numérico. Redução de ordem, se oferecida, conserva o controlador original e exige nova certificação antes de substituir.

No perfil dinâmico, começa-se com uma seção por bloco; a ordem máxima é configurável de 1 a 4 (padrão 3). Só se tenta a próxima ordem quando nenhum candidato atingiu cota de faixa inteira menor que 1, ou quando o pico amostrado do filtro ajustado excede em mais de 10% o pico da referência ponto a ponto na mesma grade. A razão amostrada é uma heurística de ajuste, sem papel probatório. Cada seção é estável, biprópria e de fase mínima por construção; a inversa usa os mesmos fatores com polos e zeros trocados. O custo cresce também com as dimensões dos blocos replicados na planta aumentada. Se o passo K ampliado exceder o orçamento, mantém-se o melhor controlador já verificado.


## Aceite

- Casos regulares comparados a Riccati como referência de teste, não segunda estratégia na bancada.
- Exemplo não quadrado, saídas não penalizadas e peso de esforço estritamente próprio. Distinguir erro de dimensão, alvo não certificado e inconclusão numérica.
- Ajuste do filtro e inverso conferido; teste de estrutura com bloco fictício retangular e contraexemplos contra certificados por grade.
- Nyquist do controlador selecionado, com polos instáveis conhecidos, risco de cancelamentos e limites de interpretação explícitos.
- Roteiro de ensino com mesma planta/controlador: estabilidade nominal, estabilidade robusta, meta robusta violada por uma perturbação admissível e segunda meta certificada com estrutura.
- Testes pelos controles reais em Chromium e Firefox, 390/1180 px, Worker Pyodide, reabertura de .ctrlab sem certificado implícito, revisão F9 e confirmação da publicação apenas na prévia. Sincronizar Wiki, manual e índice.

Referências: [Gahinet e Apkarian, 1994](https://doi.org/10.1002/rnc.4590040403); [Scherer, Gahinet e Chilali, 1997](https://doi.org/10.1109/9.599969); [MacFarlane e Postlethwaite, 1977](https://doi.org/10.1080/00207177708922217).
