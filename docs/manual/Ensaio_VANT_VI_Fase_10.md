# VANT longitudinal 6D: comparação pareada dos presets do ator

Usamos o exemplo público `docs/manual/assets/vant_longitudinal_6d.ctrlab` do ControlLab Web (commit `3aa99d1f91aaf1a257b2c7327e5f938385dabfa0`, SHA-256 `33e19774019b4e1583d1a0b208588d72b2e630f0a09ab8961906618985206b87`) e um candidato do motor da Fase 10 (árvore Python do ensaio: SHA-256 `aea6e95e71ddbc6deee7375ea121e48083a0a2ecbd53357c1747564d1baa0bb8`). Foram 28 treinos: 2 custos × 2 sementes (0 e 1) × 7 métodos. Nenhum peso pré-treinado externo foi usado. Execução CPython 3.12.16/Linux, BLAS em uma thread; não é medição no navegador.

- Custo de tempo mínimo: ℓ=1. Custo quadrático deste ensaio: ℓ=0,1 + ev²+a²+q²+pitch²+eh² + 0,1(de²+dp²), nas coordenadas do modelo.
- A–F: 1.536 pontos de treino, 96 de validação, lote 64, 40 épocas de VI harmônica, 10 de pré-treino e 12 de refinamento do ator, horizonte 16 e σ=0,12 para SCORE. Peso R=1; demais termos ativos com 0,5 (tempo) ou 50 (quadrático). R/B/C/D/E abaixo denotam componentes da perda, não os presets homônimos: A R→R; B RB→RB; C R→RC; D RB→RBD; E RB→RBE; F RB→RBDE. GPI segue a configuração legada da galeria, não as épocas de VI/ator acima.
- Mesma caixa-alvo pública, sem LQR ou Gauss–Newton, passo de comando 0,18 s com três subpassos RK4, limite de chegada 28 s e observação de 3 s após contato. Na ordem (ev,a,q,pitch,eh,rv), as partidas são (0,4;0;0;0;0,3;−0,8), (−0,4;0;0;0;−0,3;0,8), (0,35;0;0;0;−0,3;−0,6), (−0,35;0;0;0;0,3;0,6).
- Em cada par custo/semente, os seis atores são treinados independentemente com o mesmo crítico de VI (hash exato confirmado). Na parte quadrática, A fez o ajuste VI completo e B–F reutilizaram somente o crítico validado; não houve reutilização de ator. Os A–F de tempo mínimo fizeram ajuste VI completo. GPI ajusta seu próprio crítico.

## Malha fechada com o ator

Cada célula é **chegadas / permanências ininterruptas** entre quatro partidas. A permanência é observada durante a janela, não certificada para todo o tempo.

| Custo | Semente | A | B | C | D16 | E | F | GPI |
|---|---:|---|---|---|---|---|---|---|
| Tempo | 0 | 1/1 | 1/1 | 1/1 | 1/1 | 2/2 | 2/2 | 1/0 |
| Tempo | 1 | 3/3 | 3/3 | 4/4 | 4/4 | 4/4 | 4/4 | 0/0 |
| Quadrático | 0 | 1/1 | 1/1 | 2/2 | 4/4 | 2/2 | 2/2 | 1/0 |
| Quadrático | 1 | 4/4 | 4/4 | 4/4 | 4/4 | 4/4 | 4/4 | 0/0 |

## Custo até a primeira chegada: pares D16 × A/B/F

Cada comparação contém somente partidas nas quais **ambos** chegaram e permaneceram. Medianas D16 / outro; Δ é a mediana da diferença pareada D16 − outro. Sem imputação de custo para falhas, nem comparação entre custos diferentes.

| Custo | Semente | Outro | n comum | Mediana D16 / outro | Δ pareada |
|---|---:|---|---:|---|---:|
| Tempo | 0 | A | 1 | 15.660 / 18.180 | -2.520 |
| Tempo | 0 | B | 1 | 15.660 / 17.460 | -1.800 |
| Tempo | 0 | F | 1 | 15.660 / 11.700 | 3.960 |
| Tempo | 1 | A | 3 | 5.040 / 5.040 | 0.000 |
| Tempo | 1 | B | 3 | 5.040 / 5.040 | 0.000 |
| Tempo | 1 | F | 4 | 5.400 / 8.550 | 0.540 |
| Quadrático | 0 | A | 1 | 2.006 / 3.793 | -1.787 |
| Quadrático | 0 | B | 1 | 1.219 / 2.789 | -1.570 |
| Quadrático | 0 | F | 2 | 1.756 / 4.068 | -2.312 |
| Quadrático | 1 | A | 4 | 1.273 / 1.822 | -0.629 |
| Quadrático | 1 | B | 4 | 1.273 / 1.048 | 0.168 |
| Quadrático | 1 | F | 4 | 1.273 / 1.484 | -0.123 |

## Tempo e memória

Tempos em segundos: tempo de parede da chamada de treino do RPC, incluindo o diagnóstico automático do ator, mas não a repetição por enumeração. VI e ator são marcos de progresso, não tempos exclusivos. A primeira parte do ator inclui preparação de alvos. Pico RSS abrange o processo inteiro. Os tempos do cache não são comparáveis diretamente aos de ajuste completo.

| Custo | Semente | Braço | Chamada de treino (s) | VI até última época (s) | Após VI / refit até último update do ator (s) | Pico RSS (MiB) |
|---|---:|---|---:|---:|---:|---:|
| quadratic | 0 | A | 594.955 | 580.186 | 13.649 | 106.0 |
| quadratic | 1 | A | 593.163 | 578.277 | 13.912 | 106.1 |
| quadratic | 0 | B | 52.521 | — | 51.343 | 107.1 |
| quadratic | 1 | B | 52.960 | — | 52.045 | 106.9 |
| quadratic | 0 | C | 194.147 | — | 192.907 | 107.0 |
| quadratic | 1 | C | 144.406 | — | 143.370 | 106.5 |
| quadratic | 0 | D | 233.376 | — | 232.360 | 106.1 |
| quadratic | 1 | D | 235.406 | — | 234.436 | 106.1 |
| quadratic | 0 | E | 70.110 | — | 68.867 | 107.1 |
| quadratic | 1 | E | 71.584 | — | 70.582 | 106.4 |
| quadratic | 0 | F | 244.151 | — | 242.978 | 105.8 |
| quadratic | 1 | F | 253.516 | — | 252.564 | 105.6 |
| quadratic | 0 | gpi | 10.563 | — | — | 107.0 |
| quadratic | 1 | gpi | 10.814 | — | — | 107.0 |
| time | 0 | A | 548.219 | — | — | 94.6 |
| time | 1 | A | 533.510 | — | — | 94.2 |
| time | 0 | B | 552.173 | — | — | 94.5 |
| time | 1 | B | 556.349 | — | — | 94.1 |
| time | 0 | C | 748.341 | — | — | 94.5 |
| time | 1 | C | 731.926 | — | — | 94.2 |
| time | 0 | D | 759.830 | — | — | 94.4 |
| time | 1 | D | 696.055 | — | — | 94.2 |
| time | 0 | E | 625.858 | 546.523 | 78.257 | 104.5 |
| time | 1 | E | 620.905 | 536.769 | 83.295 | 104.5 |
| time | 0 | F | 855.702 | — | — | 94.4 |
| time | 1 | F | 833.360 | — | — | 94.0 |
| time | 0 | gpi | 11.860 | — | — | 93.9 |
| time | 1 | gpi | 11.614 | — | — | 94.2 |

## Leitura prática
- Tempo mínimo: D16 teve 1/1, 4/4 chegadas/permanências com ator, e 2/0, 3/0 com busca gulosa sobre o crítico nas mesmas sementes. O diagnóstico guloso não é resultado do ator.
- Quadrático: D16 teve 4/4, 4/4 chegadas/permanências com ator, e 0/0, 3/1 com busca gulosa sobre o crítico nas mesmas sementes. O diagnóstico guloso não é resultado do ator.
- Tempo mínimo, permanências agregadas em 8 partidas (sem esconder a tabela por semente): A 4/8, B 4/8, C 5/8, D 5/8, E 6/8, F 6/8, gpi 0/8. Diferenças de uma partida neste conjunto não bastam para inferir superioridade.
- Quadrático, permanências agregadas em 8 partidas (sem esconder a tabela por semente): A 5/8, B 5/8, C 6/8, D 8/8, E 6/8, F 6/8, gpi 0/8. Diferenças de uma partida neste conjunto não bastam para inferir superioridade.
D16 é mantido como ponto de partida selecionável. Neste ensaio ele teve mais permanências no quadrático, mas não foi o melhor no tempo mínimo. No quadrático, o reajuste D16 consumiu 233–235 s, contra cerca de 53 s para B; o tempo é da configuração estudada, não uma previsão de navegador. Compare também um preset mais barato, como A ou B, e escolha pela permanência e pelo custo em partidas comuns, não pelo custo das poucas tentativas bem-sucedidas. Duas sementes, quatro partidas distintas e um único modelo não demonstram superioridade, otimalidade, estabilidade assintótica nem paridade no navegador. A correção posterior do Gauss–Newton opcional não afeta estes resultados: a opção estava desligada em todos os braços; uma regressão independente confirmou igualdade com o GN desligado.
