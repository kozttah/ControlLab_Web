# Prévia 2.0: curvas de nível da função valor

- O gráfico 2D usa segmentos e bandas entre os níveis 0,1, 0,2, …, 0,9, sem alterar a malha, o valor ou a política calculados. A escala permanece fixa em [0,1].
- A grade cartesiana usa a divisão de Freudenthal do motor; a adaptativa usa seus próprios triângulos e valores nodais quando a geometria cabe no orçamento. Acima do limite de desenho, os contornos usam até 65 × 65 amostras da mesma função, com aviso no gráfico. Não há interpolação cúbica.
- Alvo, condição inicial e trajetória continuam sobrepostos. O controle que mostra a malha é só visual; não invalida a solução e mantém a seleção quando a trajetória é desenhada.
- Casos analíticos do desenho: campo afim (linhas verticais, dez bandas com área 0,1), diagonal de Freudenthal em sela, borda comum em triangulação irregular e empate exato entre nível e vértice. Teste do RPC verifica que limitar a geometria da figura não altera a política/valor no snapshot.
- Verificação local: 88 testes nativos de controle ótimo; a suíte F8 passou 200 casos (um skip de CVXPY preexistente). Em Chromium, revisão visual em 1180 e 390 px e ensaio pelo formulário com malhas uniforme, adaptativa e grade que aciona o aviso de amostragem; trajetória de referência chega ao alvo em 0,5 s nas duas primeiras. Sem alteração na edição estável.
- README, proposta técnica e roteiro Markdown/PDF revisados. A Wiki mantém o link canônico para o roteiro.
