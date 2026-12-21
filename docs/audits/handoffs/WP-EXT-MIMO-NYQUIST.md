# WP-EXT-MIMO-NYQUIST · Nyquist generalizado

Base main 4f2e555, 21/12/2026. Parecer independente F9 **accepted**.

1. F3 e F8 estenderam a correção SISO à bancada MIMO, preservando a fila do Controle Ótimo.
2. A faixa é automática por padrão. Desmarque a opção para usar os limites da bancada. O percurso inclui o fechamento mesmo com limites manuais.
3. Use Caminho em s ou z e os detalhes de cada desvio para examinar o domínio. Os desvios excluem polos de fronteira antes de calcular o determinante.
4. A origem é o ponto crítico de det(I ± GK). Contagem horária positiva, Z = P + N. O veredito exige concordância com a realização interna e condições numéricas adequadas.
5. A vista completa inclui a origem. Curva amplia a imagem. Com desvios a vista inicial privilegia a região crítica. O clique relaciona as coordenadas originais e a imagem.
6. O campo adicional contour_segments mantém as séries anteriores disponíveis. Sem realização explícita a curva permanece ilustrativa.
7. F9 verificou 12 casos com determinantes analíticos, continuidade e contagem por cruzamentos de semirreta. Os testes unitários de fronteira agora verificam o desvio e os polos fechados conhecidos.
8. Passaram 231 testes Python de F3, RPC MIMO e oráculos selecionados, 36 testes web direcionados, typecheck e inventário DOM.
9. Dois testes Chromium com Pyodide passaram em tests/e2e/test_mimo_uncertainty_e2e.py -k nyquist. Ativos do preview com bundle e módulos de frequência locais, sem recompilar Rust.
10. Entrega para main. Não altera stable nem encerra fase. A conclusão nominal não certifica robustez.
