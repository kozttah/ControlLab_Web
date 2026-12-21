# WP-EXT-SISO-PLOTS · Bancada SISO

Intervenção paralela autorizada em 21/12/2026. Base main `9aa0493`. Árvore do código e testes revisados `6c3587883e40f545adb5e083845d1a5ae6dbefd0`. Parecer independente F9 **accepted**.

## Checklist de entrega

1. F3 e F8 revisaram Bode, margens, Nyquist e lugar das raízes. A fila de Controle Ótimo e o orçamento permanente foram preservados.
2. Deixe as frequências em branco para seleção automática. Limites manuais continuam disponíveis. O discreto respeita π/Ts.
3. O passa-tudo com módulo unitário informa que a margem de fase é indeterminada. A busca de cruzamentos de fase com atraso extremo avisa quando o resultado é parcial.
4. O painel de contorno mostra os pontos efetivamente usados antes de aplicar L. Só polos de fronteira exigem desvios. Zeros de L podem levar a imagem pela origem.
5. Em Nyquist, use Completo para ver a imagem dos desvios e Curva para examinar respostas pequenas. Foco preserva a região crítica quando há desvios. Uma reta pode ser legítima, por exemplo no trecho de frequência de 1/s.
6. No lugar discreto, Foco mantém o círculo unitário legível e Completo inclui os ramos distantes. Perda de grau interrompe o traçado. Tangências entre amostras sem mudança de sinal podem escapar à detecção.
7. Contratos aditivos nos segmentos e nos ganhos. Inventário de escritas DOM revisado, sem novos pontos de escrita.
8. F9 confirmou escalas extremas, inspeção, oráculos analíticos e contratos RPC. 204 testes passaram em tests/unit/f3 e tests/oracles/test_siso*.
9. Chromium com Pyodide passou os 23 testes de tests/e2e/test_siso_nyquist_contour.py. Bundle local e módulos Python SISO atualizados sobre os ativos de preview, sem reconstruir Rust ou certificar o pacote oficial.
10. Entrega para main, sem alteração de stable. Pacote avulso sem fechamento de fase ou mudança de canal.

## Complemento F8 de 21/12/2026 · Caminho em s ou z

F9 **accepted**. O botão ao lado de Curva substitui o traçado principal pelas coordenadas originais do motor, com zoom e deslocamento. Foco, Completo e Curva restauram a resposta. As margens, o ponto crítico e a inspeção de sensibilidade ficam restritos ao plano da resposta. O painel de detalhes ampliados permanece disponível. Sem alterações de contrato, cálculo, fila ou canal. Passaram 23 testes Chromium com projeção ponto a ponto nos dois domínios, 27 testes Node, TypeScript, inventário DOM, Ruff e verificação de formatação.
