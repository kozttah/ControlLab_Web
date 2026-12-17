# Controle longitudinal de um VANT

Exemplo didático de **simulação local**, não modelo completo, controlador de voo para a aeronave real ou ensaio com vento. Os quatro primeiros estados vêm de uma linearização longitudinal aproximada em torno de voo nivelado; a cinemática de altitude mantém o seno. A densidade do ar é tratada como constante no entorno. As ações normalizadas representam desvios de profundor e potência em relação à trimagem. O alvo exige simultaneamente `|V−Vref| ≤ 0,18 m/s`, `|h−href| ≤ 1,12 m` e erros angulares limitados.

## O que significa 6D

| Coordenada | Interpretação |
|---|---|
| `ev` | V − Vref em m/s |
| `a`, `pitch` | Desvios de incidência e arfagem, em unidades de 0,1 rad |
| `q` | Velocidade de arfagem em unidades de 0,65 rad/s |
| `eh` | (h − href)/8, com h e href em metros |
| `rv` | Referência constante no trecho, Vref = 18 + 0,5·rv m/s |

Assim, V entra em d(eh)/dt e o movimento de arfagem afeta altitude e velocidade. Altitude de referência é a origem da coordenada de erro, não outro estado: essa redução é válida no modelo local sem dependência da densidade com a altitude. Cada partida usa referências constantes distintas, **não uma troca automática de referências ao longo da mesma simulação**. Para interpretar as duas primeiras partidas como comandos a partir de h = 1400 m e V = 18 m/s, tome, respectivamente, (href,Vref) = (1397,6 m, 17,6 m/s) e (1402,4 m, 18,4 m/s).

## Ajustes e comparação controlada

Tempo mínimo (`l = 1`), passo de comando 0,18 s no comparativo principal, quatro partidas oficiais, prazo de 28 s e janela pós-contato de 3 s. A mesma lei de cada método permanece ativa após o primeiro contato. “Permaneceu” significa não sair durante a janela observada, não estabilidade certificada.

| Método / condições | Chegadas | Permanência |
|---|---:|---:|
| Comandos no trim, quatro partidas | 0/4 | 0/4 |
| LQR saturado, quatro partidas | 4/4 | 4/4 |
| Malha P1, 25 ações, quatro partidas | 4/4 | 0/4 |
| Sem malha da bancada, padrão sem GN, três sementes × quatro partidas | 2/12 | 0/12 |
| Sem malha da bancada, mesmo orçamento e GN ligado, semente 0 | 0/4 | 0/4 |
| Variante offline, alvos congelados e 25 ações, cinco sementes × quatro partidas | 15/20 | 15/20 |
| Mesma variante offline, cinco sementes × 32 partidas de verificação distintas do treino | 116/160 | 116/160 |

O LQR chega nas quatro partidas em 1,26–2,34 s e permanece em 26/32 partidas do teste de sensibilidade local. A referência em malha resolve **uma fatia 5D por valor de rv**, com 16.807 nós por fatia, interpolação simplicial positiva e a mesma transição RK4 por comando constante do teste sem malha; alcança em 2,88–3,24 s. No pós-contato, a regra gulosa da malha sai e retorna. São quatro fatias conhecidas, não uma medição de escalabilidade da malha em 6D.

No ajuste do motor da bancada, camadas mais estreitas ou mais largas, B=1, 112 atualizações, mais pontos na vizinhança do alvo e passo menor não deram permanência. Ao reduzir o passo de 0,18 s para 0,12 s, a cobertura do professor na validação subiu de 44/96 para 75/96, mas a política ainda não chegou nas quatro partidas. Isso separa admissibilidade numérica de bom controle.

A variante offline não usa valores da malha nem comandos do LQR no treino. Congela o crítico anterior, avalia 25 sucessores por estado, toma o menor valor harmônico transportado e faz duas épocas de regressão nesses alvos. Treina o ator para reproduzir os comandos selecionados, em três épocas a cada quatro atualizações; na simulação roda só o ator. Usa duas camadas de 48 em cada rede, 6.144 pontos de colocação (metade concentrada no envelope interior), âncoras de valor zero no alvo e 160 atualizações. As cinco sementes deram 30, 8, 24, 22 e 32 permanências de 32; não é um resultado uniforme. Com 3.072 pontos e 200 atualizações, três sementes deram 58/96 permanências. Os resultados não isolam o efeito da busca de ações, da colocação e da cadência de atualização, nem demonstram tempo ótimo.

### Trocas de referência com o mesmo ator

Em Python, o mesmo ator da semente 0 foi aplicado a três sequências de quatro patamares (15,12 s cada, referências entre 17,6–18,4 m/s e 1397,6–1402,4 m). A cada troca, apenas as coordenadas de erro foram recalculadas, usando a inclinação local da trimagem, sem reiniciar estados físicos ou trocar o controlador. Entrou em 12/12 patamares, em 0,90–7,74 s, e não saiu até a troca seguinte. O teste só vale para o modelo local e essas sequências; a galeria executa partidas com referência fixa, não o sequenciador.

## Como repetir

- [Configuração da galeria](../manual/assets/vant_longitudinal_6d.ctrlab): sem pesos, para treinar com o motor atual. Trata-se de um desafio, não de um exemplo garantido do treinador.
- [Ensaio já treinado](../manual/assets/vant_longitudinal_6d_ensaio.ctrlab): semente 0 da variante offline, com 4/4 permanências oficiais e 30/32 no teste adicional. Abra o arquivo e clique em **Repetir testes sem retreinar**. Clicar em **Treinar e testar** usa o algoritmo da bancada, que é diferente.
- [Código da comparação](examples/vant_longitudinal_6d_comparacao.py): na raiz, rode `OPENBLAS_NUM_THREADS=1 PYTHONPATH=. python docs/audits/examples/vant_longitudinal_6d_comparacao.py --seed 0`. Passe `--mesh` para a referência em malha (precisa de Numba) ou `--sequence docs/manual/assets/vant_longitudinal_6d_ensaio.ctrlab` para as trocas de referência. O ensaio foi avaliado em simulação numérica, não em voo.

A interpretação de erros de regressão e de cobertura é compatível com a análise de [Munos e Szepesvári sobre fitted value iteration](https://jmlr.csail.mit.edu/papers/v9/munos08a.html). As hipóteses de desconto e as cotas daquele trabalho não garantem convergência deste esquema harmônico.
